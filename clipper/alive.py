# -*- coding: utf-8 -*-
"""数人头：打死他之前，两边各还活着几个。以少打多就是这样看出来的。

看顶上比分两边的头像，自己这边在左，对方在右。活着的从中间往外排，中间不空；倒下的头像会消失。
所以只要数到第几格还有人。有人的那一格全是细节，下面还有一条血条；没人的是一条平整的颜色。
"""
import numpy as np

# 两边每一格的正中间，从里往外，单位是 1080p 的像素
PLACES = np.array([[730, 664, 598, 532, 466], [1191, 1257, 1323, 1389, 1455]])
ACROSS, ROWS = np.arange(-24, 25, 4), slice(5, 23)      # 每一格切多大：横着 13 列，竖着是小图的 18 行

BAR = np.zeros((6, 13))                                 # 血条：和头像一样宽的一条亮线，上下左右都比它暗
BAR[2:4, 1:12] = 1
BAR = (BAR - BAR.mean()) / np.linalg.norm(BAR - BAR.mean())


def cells(full, info):
    """从整屏的小图里把十格都切出来，切成一样大：2 边 x 5 格 x 18 x 13 x 3"""
    h, w = full.shape[:2]
    k = w / h * info["h"] / info["w"] / 4               # 界面跟着屏幕的高度变大变小，小图却总是 16:9
    x = w / 2 + (PLACES[..., None] + ACROSS - 960) * k
    i, a = x.astype(int), full[ROWS].astype(np.float32)
    f = (x - i)[None, ..., None]
    return np.moveaxis(a[:, i] * (1 - f) + a[:, i + 1] * f, 0, 2)


def likely(cell):
    """每一格里有没有人：正数是有，负数是没有，离 0 越远越肯定"""
    a = cell[..., 1:12, 1:12, :]
    d = np.abs(np.diff(a, axis=-2))[..., 1:, :, :].mean(-1) + np.abs(np.diff(a, axis=-3))[..., 1:, :].mean(-1)
    quarters = d.reshape(d.shape[:-2] + (2, 5, 2, 5)).mean((-1, -3))
    detail = np.log(quarters + 2).mean((-1, -2))        # 四个角都要有细节，狙击镜的边框斜着穿过去的不算
    g = cell[..., 12:18, :, :].min(-1)
    g = g - g.mean((-1, -2), keepdims=True)
    bar = (g * BAR).sum((-1, -2)) / (np.sqrt((g ** 2).sum((-1, -2))) + 15)
    return 7.5 * (detail - 3.28) + 3.5 * bar


def count(pictures, info):
    """pictures 是一小会儿里的几张整屏小图。返回 (自己这边几个, 对方几个)，看不出来返回 None"""
    if not len(pictures):
        return None
    same = np.mean([cells(p, info) for p in pictures], 0)       # 叠在一起：会动的背景糊掉了，头像不会
    total = np.cumsum(np.clip(likely(same), -6, 6), 1)
    mine, theirs = (int(np.argmax(np.r_[0, t])) for t in total)         # 数到第几格最说得通
    return (max(mine, 1), theirs) if mine or theirs else None           # 能打死人，自己这边至少有自己
