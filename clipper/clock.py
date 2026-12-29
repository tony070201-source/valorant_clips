# -*- coding: utf-8 -*-
"""读顶上中间的计时器：一回合分出输赢以后，画面到什么时候为止还是这一回合的。

分出输赢以后还能走动 7 秒左右，再一下子回到出生点，计时器从 0:29（换边的时候是 0:44）往下数。
整场打完的没有下一回合，放完 VICTORY 才换画面。
比分有时候挡住了，过一会儿才看得见。那时计时器要是已经在数下一回合买枪的时间，就知道其实早就分出输赢了。
"""
from functools import lru_cache

import numpy as np

from .score import blur
from .shapes import SHAPES

SURE = .6                       # 多像才算。量过三十万张小图，这么像的几乎都和前后几张对得上
BUY, SWAP = 29.6, 44.6          # 从回到出生点到计时器数完有几秒，换边的时候长一点
WALK, USUAL, LATEST = 6.0, 6.5, 9.6     # 从分出输赢到回到出生点：最少、看不清的时候当成、最多几秒
JUMP, AWAY = 25, 35             # 前后两张小图差这么多，是换了地方；差得更多，可能是切出去了
OLD = .35                       # 回到出生点以后，计时器还停在上一回合的 0:00，最多这么久。量过的 632 次里最久 0.26 秒


def strokes(img):
    """比分那一块（360 x 44）正中间，计时器的白色笔画"""
    low = img[:, 110:250].min(-1).astype(np.float32)
    return np.clip(low - blur(low, 7), 0, None)[4:38, 25:115]


def _grow(a, tall):
    """把一个小图案放大到 tall 行"""
    y, x = np.linspace(0, a.shape[0] - 1, tall), np.linspace(0, a.shape[1] - 1, round(a.shape[1] * tall / a.shape[0]))
    a = np.array([np.interp(x, range(a.shape[1]), row) for row in a])
    return np.array([np.interp(y, range(a.shape[0]), col) for col in a.T]).T


def face(seconds):
    """还剩 seconds 秒时，计时器在 strokes 那一块里的样子，四周多留 4 格。数字和比分是一样的字，高 25 格"""
    a, shapes = np.zeros((42, 98), np.float32), dict(SHAPES["score"])
    for c, middle in zip("%d%02d" % divmod(seconds, 60), (26, 52, 71)):
        p = _grow(shapes[c], 25)
        x = middle - p.shape[1] // 2 - 2 * (c == "1")
        a[6:31, x:x + p.shape[1]] = p
    a[15:19, 37:41] = a[27:31, 37:41] = 1                   # 冒号
    return a


@lru_cache(None)
def _faces():
    """0:00 到 1:39，每个都上下左右错开一两格各来一遍"""
    a = np.array([f[4 - y:38 - y, 4 - x:94 - x].ravel() for f in map(face, range(100)) for y in range(-2, 3) for x in (-1, 0, 1)])
    a -= a.mean(1, keepdims=True)
    return a / np.linalg.norm(a, axis=1, keepdims=True)


def read(shown):
    """shown 是一串 strokes。返回每张上还剩几秒，看不清的、不是计时器的是 -1"""
    q = np.asarray(shown, np.float32).reshape(len(shown), -1)
    q = q - q.mean(1, keepdims=True)
    q /= np.linalg.norm(q, axis=1, keepdims=True) + 150
    like = (q @ _faces().T).reshape(len(q), 100, -1).max(2)
    return np.where(like.max(1) > SURE, like.argmax(1), -1)


def tiny(img):
    """整屏的小图（320 x 180）再缩到 16 x 9"""
    return img.reshape(9, 20, 16, 20, 3).mean((1, 3)).astype(np.float32)


def changes(shown):
    """shown 是一串 tiny。返回每一张和下一张差多少，最后一张是 0；还有哪些不动：
    网页、桌面是一点都不动，菜单后面的游戏还在动，不过暗下来了，看不大出来。只是站着不动、被闪光晃白的不算"""
    change = np.append(np.abs(np.diff(shown, axis=0)).mean((1, 2, 3)), 0)
    return change, change < np.where(np.mean(shown, (1, 2, 3)) < 70, 8, 1)


def begins(ts, left, change, halfway):
    """每个新回合开始以前的最后一张是第几张。halfway 是哪几张上刚好打完了一半，那要从 0:44 数起。

    计时器读到刚开始数的那几秒，前面不是一路数下来的，后面接着往下数，这时候已经在出生点了；
    再往前找画面整个换掉的那一下。照计时器往回算，那时早就开始了的，是从别的窗口切回来，不是换回合。
    录像马上就完了的，来不及数下去，接着还有一张对得上就行。"""
    out = []
    for j in np.flatnonzero(np.isin(left, (27, 28, 29, 42, 43, 44))):
        near = np.flatnonzero((np.abs(ts - ts[j]) <= 3) & (left >= 0))
        fits = near[np.abs(left[j] - left[near] - (ts[near] - ts[j])) <= 1.1]
        after, soon = (near > j).sum(), ts[-1] - ts[j] < 1.5
        if out and ts[j] - ts[out[-1]] < 20 or (fits < j).any() or (fits > j).sum() < max(1 if soon else 3, .7 * after) or \
                len(set(left[fits])) < 2 and not soon:
            continue
        long = left[j] >= 30 or halfway[j]
        late = (44 if long else 29) - left[j]               # 读到的时候已经数了几秒
        began = np.median(ts[fits] + left[fits]) - (SWAP if long else BUY)
        before = [i for i in range(j) if ts[j] - ts[i + 1] < .65 + late and ts[i + 1] < began + 1]
        if before:
            out.append(next(i for i in before if change[i] >= .6 * change[before].max()))
    return out


def left_game(ts, end, start, change, still, seen):
    """从第 end 秒分出输赢，到第 start 秒下一回合开始，中间切出去看别的（菜单、网页）的几段 [(从, 到)]：
    画面一下子整个变了，比分和计时器都看不见，画面多半不动。下一回合开始了还没回来的，到 start 为止；
    早就回来了的，看了差不多一秒才算"""
    shown, out = int(np.searchsorted(ts, start, "right")), []
    good = np.flatnonzero(seen[:shown])
    for i, back in zip(good, [*good[1:], shown]):
        if back - i < 3 or ts[back - 1] <= end or back < shown and ts[back - 1] - ts[i + 1] < .95:
            continue
        if change[i:i + 2].max() >= AWAY and still[i + 2:back].mean() >= .5:         # 不用全都不动，最后有一下是切回来的
            out.append((float(ts[max(i - 1, 0)]), float(ts[back]) if back < shown else start))      # 最后一张上往往已经盖着切换窗口的小图了，再往前一张
    return out


def aftermath(ts, ends, left, change, still, mine, theirs):
    """每一回合是什么时候分出输赢的、画面到第几秒为止还是这一回合的 [(几秒, 几秒)]，
    还有那以前切出去看别的了的几段 [(从, 到)]。

    ends 是比分变了的时刻，看到得晚了的会往前挪；left 是每个时间计时器上还剩几秒；change、still 见 changes；
    mine、theirs 是两边的比分，看不清的是 -1。"""
    both, top = (mine >= 0) & (theirs >= 0), np.maximum(mine, theirs)
    seen, halfway = both | (left >= 0), both & np.isin(mine + theirs, (12, 24))        # 打了 12 回合换边，打了 24 回合开始加时
    starts, out, away = [float(ts[i]) for i in begins(ts, left, change, halfway)], [], []
    old = np.pad((left >= 0) & (left < 8), 1)                                   # 上一回合剩下的几秒。前后两张都不是的，是看错了
    old = old[1:-1] & (old[:-2] | old[2:])
    for end in ends:
        soon = np.flatnonzero((ts > end) & (ts < end + 3.2) & (left >= 8) & (left < 45))
        after = np.flatnonzero((ts > end - .1) & (ts < end + LATEST))
        if len(soon) >= 3:                                          # 刚分出输赢时最多还剩 7 秒，这早就是下一回合了
            zero = float(np.median(ts[soon] + left[soon]))          # 买枪的时间什么时候数完
            start = next((s for s in starts if min(abs(s + BUY - zero), abs(s + SWAP - zero)) < 1.5),
                         zero - (SWAP if left[soon].max() >= 30 or halfway[soon].any() else BUY) - .3)
        else:
            start = next((s for s in starts if end <= s <= end + LATEST), None)
        until = start
        if start is None:                                           # 天太亮看不清计时器的、打完整场的、录像先完了的，只看画面
            own = float(ts[after][old[after]].max(initial=end))     # 最后看见这一回合的计时器，是第几秒
            first = ts[-1] - own < .5 or ts[-1] <= end + LATEST and top[after].max(initial=-1) >= 13     # 录像先完了：计时器还在，或者正在放 VICTORY
            until = next((float(ts[i]) for i in after if ts[i] >= end + 5.8 and change[i] >= JUMP and own - ts[i + 1] < OLD),
                         end + LATEST if first else max(own - OLD, end + USUAL))
        over = end if start is None else min(end, start - WALK)
        again = seen[(ts > until) & (ts < until + 40)].sum() > 5    # 后来又看得见比分，这一场还没完
        if again or top[after].max(initial=-1) < 13:                # 打完整场的，放 VICTORY 的时候比分也看不见
            away += left_game(ts, over, until, change, still, seen)
        out.append((over, until))
    return out, away
