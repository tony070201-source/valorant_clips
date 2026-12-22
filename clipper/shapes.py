# -*- coding: utf-8 -*-
"""认数字和图标用的小图案，存在 shapes.txt 里，直接就能看出画的是什么。"""
import os

import numpy as np

LEVELS = ".,:-=+*#%@"        # 从暗到亮十级


def load():
    """返回 {种类: [(名字, 图案)]}，图案的值从 0 到 1。同一个名字可以有几种样子。"""
    out, name, rows = {}, None, []

    def done():
        if name:
            kind, _, label = name.partition(" ")
            a = np.array([[LEVELS.index(c) for c in r] for r in rows], np.float32) / 9
            out.setdefault(kind, []).append((label, a))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "shapes.txt"), encoding="utf-8") as f:
        for line in f.read().splitlines():
            if line.startswith("[") and line.endswith("]"):
                done()
                name, rows = line[1:-1], []
            elif not line:                    # 空行结束一个图案，后面可以写说明
                done()
                name = None
            elif name:
                rows.append(line)
    done()
    return out


SHAPES = load()


def unit(v):
    """减去平均、长度变成 1，两个相乘就是相似度"""
    v = v - v.mean()
    return v / (np.linalg.norm(v) + 1e-3)
