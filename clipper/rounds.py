# -*- coding: utf-8 -*-
"""分回合：看顶上的比分什么时候变，再挑出要剪的那一回合。"""
import re

import numpy as np


def _blur(a, r):
    k = 2 * r + 1
    p = np.pad(a, ((0, 0), (r, r), (r, r)), mode="edge")
    c = np.cumsum(np.cumsum(np.pad(p, ((0, 0), (1, 0), (1, 0))), 1), 2)
    return (c[:, k:, k:] - c[:, :-k, k:] - c[:, k:, :-k] + c[:, :-k, :-k]) / (k * k)


def round_changes(ts, sc):
    """比分数字变化的时刻（= 一回合结束）"""
    n = len(ts)
    if n < 10:
        return []
    low = sc.min(-1).astype(np.float32)                  # 白色笔画在三个通道里都亮
    hp = np.clip(low - _blur(low, 7), 0, None)[:, 8:40]
    k = int(np.clip(round(3.0 / max(float(np.median(np.diff(ts))), .05)), 4, 14))
    sim = np.ones(n)
    for x0, x1 in ((26, 62), (300, 336)):                # 左边比分、右边比分
        q = hp[:, :, x0:x1].reshape(n, -1)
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


def _numbered(kills):
    """从本回合第三杀起，游戏在旁边标 III、IV、V……。按这个找出：
    哪些击杀和前一杀肯定是同一回合，哪些肯定是一个回合的第一杀。"""
    same, first = set(), set()
    for i, k in enumerate(kills):
        if k.number < 3:
            continue
        j, n = i, k.number - 1                             # 往前应该还有 n 杀，编号要对得上
        while n and j and kills[j - 1].number == (n if n >= 3 else 0):
            j, n = j - 1, n - 1
        same.update(range(j + 1, i + 1))
        if not n:
            first.add(j)
    return same, first


def split_rounds(kills, changes):
    """把击杀按回合分组。先信游戏标的数字，数字看不出来的再看比分：
    比分变了以后 9 秒内的击杀仍算上一回合。"""
    def apart(a, b):
        return b.time - a.time > 100 or any(a.time - 3 < c and b.time > c + 9 for c in changes)
    counted = [k for k in kills if not k.ult]
    same, first = _numbered(counted)
    groups = []
    for i, k in enumerate(counted):
        g = groups[-1] if groups else []
        if not g:
            new = True
        elif i in same:
            new = False
        elif i in first:
            new = True
        elif not k.number:                                 # 该标数字却没标，说明换回合了
            new = len(g) >= 2 or g[-1].number > 0 or apart(g[-1], k)
        else:
            new = g[-1].number >= k.number or apart(g[-1], k)
        if new:
            groups.append([])
        groups[-1].append(k)
    for k in kills:                                        # 对方大招里的那些不算数，跟着最近的一杀走
        if k.ult:
            near = [(abs(k.time - x.time), i) for i, g in enumerate(groups) for x in g
                    if not apart(*sorted((k, x), key=lambda v: v.time))]
            if near:
                g = groups[min(near)[1]]
                g.append(k)
                g.sort(key=lambda v: v.time)
            else:
                groups.append([k])
    return sorted(groups, key=lambda g: g[0].time)


def count(group):
    """这一回合录到几杀，和游戏的算法一样"""
    return sum(not k.ult for k in group)


def hint(name):
    """从名字里看这个片段应该有几杀：5k / ace / 1v4"""
    n = name.lower()
    m = re.findall(r"(\d)k\b", n)
    if m:
        return max(int(x) for x in m)
    if re.search(r"\bace\b", n):
        return 5
    m = re.findall(r"1v(\d)", n)
    return int(m[-1]) if m else None


def choose(groups, want, named=True):
    """名字写了几杀 -> 找够数的那一回合；没写几杀 -> 最后有击杀的那一回合；
    没改过名的录像 -> 击杀最多的那一回合。相同取更靠后的。"""
    if not groups:
        return []
    if named and not want:
        return groups[-1]
    best = None
    for g in groups:
        n = min(count(g), want) if want else count(g)
        if best is None or n >= best[0]:
            best = (n, g)
    return best[1]
