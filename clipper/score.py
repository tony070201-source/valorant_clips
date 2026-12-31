# -*- coding: utf-8 -*-
"""读顶上的比分：每一回合什么时候结束，是谁赢的。

比分只会一分一分往上加，所以读出来的数字正好多 1，才是一回合结束。
死斗、团队死斗没有回合，那里不是比分，读不出来，就只看那块画面什么时候变。
"""
from functools import lru_cache

import numpy as np

from .shapes import SHAPES

ROWS = 27                       # 数字那一块高 32、宽 36，最下面几行常有别的东西，不看
SURE, LEAD = .75, .03           # 多像才算，还要比第二像的数字像出多少（12 和 13 本来就很像）


def blur(a, r):
    """每一格换成周围 (2r+1) x (2r+1) 格的平均"""
    k = 2 * r + 1
    c = np.cumsum(np.cumsum(np.pad(np.pad(a, r, mode="edge"), ((1, 0), (1, 0))), 0), 1)
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def digits(img):
    """比分那一块（360 x 44）里，左右两个比分数字的白色笔画。左边是自己这一队"""
    low = img.min(-1).astype(np.float32)                 # 白色笔画在三个通道里都亮
    hp = np.clip(low - blur(low, 7), 0, None)[8:40]
    return np.stack([hp[:, 26:62], hp[:, 300:336]])


def number(n):
    """数字 n 在那一块里的样子。每一位占 13 格宽，两位数中间空 3 格"""
    a, shapes = np.zeros((32, 36), np.float32), dict(SHAPES["score"])
    for c, left in zip(str(n), (12,) if n < 10 else (4, 20)):
        p = shapes[c]
        x = left + (13 - p.shape[1]) // 2 - (c == "1")
        a[4:4 + p.shape[0], x:x + p.shape[1]] = p
    return a


@lru_cache(None)
def _all_numbers():
    """0 到 99，每个都上下左右错开几格各来一遍"""
    big = [np.pad(number(n), 4) for n in range(100)]
    a = np.array([b[4 - y:4 - y + ROWS, 4 - x:4 - x + 36].ravel() for b in big for y in range(-3, 4) for x in range(-2, 3)])
    a -= a.mean(1, keepdims=True)
    return a / np.linalg.norm(a, axis=1, keepdims=True)


def read(shown):
    """shown 是同一边的一串小图。返回每张上的数字，看不清的是 -1"""
    q = np.asarray(shown, np.float32)[:, :ROWS].reshape(len(shown), -1)
    q = q - q.mean(1, keepdims=True)
    q /= np.linalg.norm(q, axis=1, keepdims=True) + 150  # 几乎全黑的，别把一点点噪点放大
    like = (q @ _all_numbers().T).reshape(len(q), 100, -1).max(2)
    second, top = np.sort(like, 1)[:, -2:].T
    return np.where((top >= SURE) & (top - second >= LEAD), like.argmax(1), -1)


def went_up(ts, numbers):
    """一边的比分加一分的时刻。连着三次读到新的数字才算；以前到过的数字不算，那是数字被挡了一下"""
    now, seen, new, out = None, set(), [], []
    for t, n in zip(ts, numbers):
        if n < 0 or n == now:
            new = new if n < 0 else []
            continue
        new = new + [t] if new and n == last else [t]
        last = n
        if len(new) == 3:
            if now is not None and n == now + 1 and n not in seen:
                out.append(float(new[0]))
            seen.add(n)
            now, new = n, []
    return out


def jumps(ts, shown):
    """没有回合的模式：那块画面变了的时刻，多半是谁打死了谁。shown 是每个时间的 digits"""
    n = len(ts)
    k = int(np.clip(round(3.0 / max(float(np.median(np.diff(ts))), .05)), 4, 14))
    sim = np.ones(n)
    for side in (0, 1):
        q = np.array([d[side].ravel() for d in shown])
        q = q - q.mean(1, keepdims=True)
        q /= np.linalg.norm(q, axis=1, keepdims=True) + 1e-3
        for i in range(k, n - 3):
            a, b = np.median(q[i - k:i], 0), np.median(q[i:i + k], 0)
            sim[i] = min(sim[i], float((a * b).sum() /
                                       (np.linalg.norm(a) * np.linalg.norm(b) + 1e-6)))
    out, i = [], 0
    while i < n:
        if sim[i] < .78:
            j = i
            while j + 1 < n and sim[j + 1] < .78:
                j += 1
            out.append(float(ts[i + int(sim[i:j + 1].argmin())]))
            i = j
        i += 1
    return out


def both(shown):
    """shown 是每个时间的 digits。返回每个时间自己、对方的比分"""
    return [read([d[side] for d in shown]) for side in (0, 1)]


def round_ends(ts, shown, mine, theirs):
    """shown 是每个时间的 digits，mine、theirs 见 both。返回 (每一回合结束的时刻, 其中自己赢的)。没有回合的模式，第二个是 None"""
    if len(ts) < 10:
        return [], None
    if np.mean([mine >= 0, theirs >= 0]) < .1:
        return jumps(ts, shown), None
    won = went_up(ts, mine)
    return sorted(won + went_up(ts, theirs)), won
