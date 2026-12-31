# -*- coding: utf-8 -*-
"""看小地图上面写的地名：残局里隔得比较久的两杀，中间是不是一直守在同一个地方。

守在一个地方等人的，隔得久一点也有东西看，不剪开；到处跑的照旧剪掉（见 pick.linked）。
不认字，只比前后写的像不像。整段录像的小图里看不清这几个字，所以回去读原片，不过只读两杀中间的，一两秒就好。
"""
import time

import numpy as np

from . import reader

PLACE = (300, 34, [("place", 300, 34, 0, 0)])
SHORT, LONG = 10, 60        # 隔这么多秒以内的本来就连着，更久的怎么都会剪掉，都不用看
WHITE, PALE = 190, 40       # 字是白的：最暗的颜色也有这么亮，三种颜色差得不到这么多
FEW, MANY = 60, 950         # 白的不到这么多格，没有字；最长的地名也就 900 多格，更多的是闪光、白墙，看不清
SPACE = 14                  # 一个地名里的字，中间隔得不到这么多列；隔得更远的不是地名
OTHER = .75                 # 只有一张图上有的笔画，到了大写字母高度的这么多倍，是两个地名。看得清楚的图里，同一个地名最多 .64 倍，
                            # 只差一个字母的（B Link 和 C Link）至少 .9 倍。不能只看有几格：小地图可以调小，字也跟着小


def strokes(img):
    """地名的白色笔画，看不清的是 None。最上面几行是别的数字，不要；下面是小地图，左右隔得远的也是别的东西，只留最大的一块"""
    f = img[7:31].astype(np.int16)
    ink = (f.min(-1) > WHITE) & (np.ptp(f, -1) < PALE)
    for part, space in (ink, 1), (ink.T, SPACE):            # 先一行一行地看，再一列一列地看
        lines = np.flatnonzero(part.any(1))
        name = max(np.split(lines, np.flatnonzero(np.diff(lines) > space) + 1), key=lambda k: part[k].sum())
        part[np.setdiff1d(lines, name)] = False
    return ink if FEW <= ink.sum() <= MANY else None


def tall(ink):
    """第一个字母有几行高。地名都是大写字母开头的；后面的 g、y 会伸到下面去，不能算"""
    columns = np.flatnonzero(ink.any(0))
    first = np.split(columns, np.flatnonzero(np.diff(columns) > 1) + 1)[0]
    return np.ptp(np.flatnonzero(ink[:, first].any(1))) + 1


def share(names):
    """names 是每张图上的笔画，看不清的是 None。看得清的里面，最多有多少（0 到 1）写的是同一个地方；看得清的太少，是 0"""
    clear = [n for n in names if n is not None]
    if len(clear) < max(len(names) / 2, 5):
        return 0.0
    ink = np.array(clear)
    near = np.any([np.roll(ink, move, (1, 2)) for move in ((0, 0), (0, 1), (0, -1), (1, 0), (-1, 0))], 0)   # 上下左右差一格的也算重合
    ink, near = (x.reshape(len(clear), -1).astype(np.float32) for x in (ink, near))
    alone = ink.sum(1)[:, None] - ink @ near.T
    return float((alone + alone.T < OTHER * np.median([tall(n) for n in clear])).mean(1).max())


def stayed(path, info, keys, a, b):
    """从 a 秒到 b 秒，有多少（0 到 1）待在同一个地方。keys 是录像里的关键帧，只读它们最快；隔得太远的，每 GRID 秒读一张"""
    want, seen = [t for t in keys if a <= t <= b], []
    dense = (b - a) / (len(want) + 1) > reader.MAX_GAP
    if dense:
        want = reader.moments(a, b)
    reader.fetch(path, info, PLACE, want, dense, lambda t, img: seen.append(strokes(img)), reader.Reading(), time.monotonic() + 60)
    return share(seen + [None] * (len(want) - len(seen)))
