# -*- coding: utf-8 -*-
"""认数字和图标用的小图案，存在 shapes.txt 里，直接就能看出画的是什么。"""
import os
import re

import numpy as np

LEVELS = ".,:-=+*#%@"        # 从暗到亮十级


def parse(rows):
    """几行字变成图案，值从 0 到 1。每行后面暗的可以不写"""
    wide = max(map(len, rows), default=0)
    return np.array([[max(LEVELS.find(c), 0) for c in r.ljust(wide)] for r in rows], np.float32, ndmin=2) / 9


def draw(a):
    """图案变成几行字，和 parse 反过来。全暗的一行也留一个点：空行是图案的结尾"""
    return ["".join(LEVELS[int(v)] for v in row).rstrip(LEVELS[0]) or LEVELS[0] for row in np.rint(np.asarray(a) * 9)]


def read(path):
    """读一个这样的文件：[(方括号里的名字, 图案)]，按写的顺序。只认图案用的那十个字符，别的都是说明"""
    out, name, rows = [], None, []
    with open(path, encoding="utf-8-sig") as f:
        for line in f.read().splitlines() + [""]:
            line = line.strip()
            heading = re.fullmatch(r"[\[【](.*)[\]】]", line)
            if heading or not line and rows:                        # 空行结束一个图案，后面可以写说明
                out += [(name, parse(rows))] if name and rows else []
                name, rows = None, []
            if heading:
                name = heading[1].strip()
            elif name and line and set(line) <= set(LEVELS):
                rows.append(line)
    return out


def load():
    """返回 {种类: [(名字, 图案)]}。同一个名字可以有几种样子。"""
    out = {}
    for name, a in read(os.path.join(os.path.dirname(os.path.abspath(__file__)), "shapes.txt")):
        kind, _, label = name.partition(" ")
        out.setdefault(kind, []).append((label, a))
    return out


SHAPES = load()


def unit(v):
    """减去平均、长度变成 1，两个相乘就是相似度"""
    v = v - v.mean()
    return v / (np.linalg.norm(v) + 1e-3)
