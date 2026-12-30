# -*- coding: utf-8 -*-
"""看小地图上面写的地名：残局里隔得比较久的两杀，中间是不是一直守在同一个地方。

守在一个地方等人的，隔得久一点也有东西看，不剪开；到处跑的照旧剪掉（见 pick.linked）。
不认字，只比前后写的像不像。整段录像的小图里看不清这几个字，所以回去读原片，不过只读两杀中间的关键帧，一两秒就好。
"""
import numpy as np

from . import reader

PLACE = (300, 34, [("place", 300, 34, 0, 0)])
SHORT, LONG = 10, 60        # 隔这么多秒以内的本来就连着，更久的怎么都会剪掉，都不用看
WHITE, PALE = 190, 40       # 字是白的：最暗的颜色也有这么亮，三种颜色差得不到这么多
FEW, MANY = 60, 2000        # 白的不到这么多格，没有字；更多的是闪光、白墙，看不清
SURE = .6                   # 笔画有这么多重合，算是同一个地名


def strokes(img):
    """地名的白色笔画，看不清的是 None。最上面几行是别的数字，不要"""
    f = img[7:31].astype(np.int16)
    ink = (f.min(-1) > WHITE) & (np.ptp(f, -1) < PALE)
    return ink if FEW <= ink.sum() <= MANY else None


def share(names):
    """names 是每张图上的笔画，看不清的是 None。看得清的里面，最多有多少（0 到 1）写的是同一个地方；看得清的太少，是 0"""
    clear = [n for n in names if n is not None]
    if len(clear) < max(len(names) / 2, 5):
        return 0.0
    ink = np.array(clear, np.float32).reshape(len(clear), -1)
    size = ink.sum(1)
    return float((ink @ ink.T > SURE * np.maximum(size, size[:, None])).mean(1).max())


def stayed(path, info, keys):
    """keys 是一段时间里的关键帧。这段时间里，有多少（0 到 1）待在同一个地方"""
    seen = {}

    def on_frame(t, img):
        i = int(np.argmin(np.abs(np.array(keys) - t)))
        if abs(keys[i] - t) < .003:
            seen[i] = strokes(img)
    for way in reader.ways(info, False) if len(keys) else ():
        if len(seen) < .9 * len(keys):                      # 有的解码器会中途停下，换一种再读
            reader.decode(path, info, PLACE, way, keys[0], keys[-1], False, on_frame)
    return share([seen.get(i) for i in range(len(keys))])
