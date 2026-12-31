# -*- coding: utf-8 -*-
"""手上拿的是不是当武器用的大招：Jett 的飞刀、Neon 的大招、Chamber 的大狙。

看子弹那一角：飞刀和 Neon 的大招有自己的图标，Chamber 的备弹一直是 0。这几样的位置都是固定的。
知道从什么时候拿出来、什么时候用完，用它打死人的那一处就能把整个大招留下来（留到哪里见 pick.whole）。
"""
import numpy as np

from .shapes import SHAPES, unit

# 图案左上角在子弹那一块（160 x 60）的哪里 (y, x)，多像才算。真的都在 .6 以上，飞刀和 Neon 的别的都在 .5 以下；
# Chamber 的只是普通子弹图标加一个 0，别的数字也有点像，所以要严一点
AT = {"knife": (20, 90, .6), "overdrive": (20, 107, .6), "tour de force": (20, 90, .75)}


def in_hand(corner):
    """corner 是子弹那一块。返回手上的大招：knife / overdrive / tour de force，都不是就是空的"""
    white = np.clip((corner.min(-1).astype(np.float32) - 130) / 90, 0, 1)
    best = [(0.0, "")]
    for name, shape in SHAPES["held"]:
        (y, x, enough), (h, w), u = AT[name], shape.shape, unit(shape)
        win = np.lib.stride_tricks.sliding_window_view(white[y - 1:y + h + 1, x - 2:x + w + 2], (h, w))      # 位置差一两格不要紧
        win = win.reshape(-1, h, w) - win.mean((-1, -2)).reshape(-1, 1, 1)
        s = float(((win * u).sum((1, 2)) / (np.linalg.norm(win, axis=(1, 2)) + .8)).max())
        if s > enough:
            best.append((s, name))
    return max(best)[1]


def stretches(times, held):
    """held 是每个时间的 in_hand。返回 [[哪个大招, 从, 到]]：有几秒看不清的连起来，一闪而过的不算"""
    out = []
    for t, name in zip(times, held):
        if name and out and out[-1][0] == name and t - out[-1][2] <= 3:
            out[-1][2] = float(t)
        elif name:
            out.append([name, float(t), float(t)])
    return [[name, round(a, 2), round(b, 2)] for name, a, b in out if b - a > .6]
