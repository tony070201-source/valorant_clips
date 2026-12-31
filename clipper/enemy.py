# -*- coding: utf-8 -*-
"""狙击枪的一次击杀难不难：敌人露头多久就被打中、他跑得多快、准星追了多远、之前有没有被闪。

敌人身上有一圈红色的轮廓，用它认人。从开枪那一刻往回，一张一张地找他在哪儿：镜头转了多少能量出来
（moves.Lens），所以知道他在上一张图里大概会在什么位置。往回找不到了，就是他刚露头的时候。

用的是扫描时存下来的、每秒 60 张的小图：整屏缩成 480 x 270，准星周围 240 x 240 是原来的大小。
"""
from collections import namedtuple

import numpy as np

from . import moves, reader

SNIPERS = {"operator", "marshal", "outlaw", "tour de force"}

# seen 是露头多少秒以后开的枪，0 是开枪时根本看不见他（隔着墙、烟）；aimed 是露头以后准星走了多少度；
# speed 是他在屏幕上每秒移动几度；size 是他看起来多大（度）；
# blind 是多少秒以前还被闪着或者在烟里、什么都看不见，没有过是 None
Foe = namedtuple("Foe", "seen aimed speed size blind")

W, H = 480, 270
CX, CY = W // 2, H // 2
FOCAL = H * 8 / 9 / np.tan(np.radians(moves.FOV / 2))
X, Y = np.meshgrid(np.arange(W), np.arange(H))

# 这些地方的红色不是敌人：比分、小地图、击杀提示、屏幕下方、击杀时的骷髅图标
HUD = (Y < 22) | (Y < 112) & (X < 118) | (Y >= 20) & (Y < 98) & (X >= 352) | (Y >= 232) | \
      (Y >= 205) & (X >= 215) & (X < 265)
OWN_GUN = (X > 283) & (Y > 136) | (X > 195) & (Y > 158)    # 没开镜时自己的枪和手
RING = np.hypot(X - CX, Y - CY)                            # 开镜以后，离中间多远是镜框


# ---------------------------------------------------------------- 每张图里有什么
def scoped(aim):
    """有没有开镜：狙击镜的横线和竖线从中间穿过，比两边都暗"""
    g, far, beside = aim.astype(np.float32).mean(-1), np.r_[4:104, 136:236], [114, 115, 125, 126]
    down = g[:, far][:, :, beside].mean(-1) - g[:, far][:, :, 118:123].min(-1)
    across = g[:, beside][:, :, far].mean(1) - g[:, 118:123][:, :, far].min(1)
    return np.minimum((down > 5).mean(1), (across > 5).mean(1)) > .55


def steady(sc, shot):
    """补上中间漏认的；开枪前十几张里开着镜，就当作一直开到开枪"""
    sc, on = sc.copy(), np.where(sc)[0]
    for a, b in zip(on, on[1:]):
        if b - a <= 9:
            sc[a:b] = True
    if sc[max(0, shot - 14):shot].any():
        sc[np.where(sc[:shot])[0][-1]:shot] = True
    return sc


def solid(mask, n=5, rim=0):
    """成片的红色：放得下 n x n 的方块。轮廓是细线，放不下。rim 是边上再多算几个像素"""
    for axis in (1, 2):
        mask = np.logical_and.reduce([np.roll(mask, -i, axis) for i in range(n)])
    for axis in (1, 2):
        mask = np.logical_or.reduce([np.roll(mask, i, axis) for i in range(-rim, n + rim)])
    return mask


def reds(aim, full, sc, turned):
    """每张图里哪些像素可能是敌人的红色轮廓，还有所有偏红的像素（包括墙、箱子这些）"""
    def strong(a, bright, more):
        r, g, b = np.moveaxis(a.astype(np.int16), -1, 0)
        over = r - np.maximum(g, b)
        red = (r > bright) & (over > more)
        return red, red & (2 * (g - b) < over)               # 后一个去掉了橙色的墙和箱子
    every, out = strong(full, 125, 50)
    near = strong(aim, 150, 75)[1]                           # 准星周围有原来大小的，轮廓很细也看得清
    near[:, 117:124, 117:124] = False                        # 狙击镜正中间的红点
    near = near.reshape(len(aim), 60, 4, 60, 4).sum((2, 4)) >= 3
    out[:, CY - 30:CY + 30, CX - 30:CX + 30] = near
    out &= ~solid(every) & ~solid(every, 9, 1)
    out[:, HUD] = False
    out[~sc] &= ~OWN_GUN
    out[sc] &= RING < 172
    for which, most in ((sc, .6), (~sc, .7)):
        weight = np.r_[0, np.hypot(*turned.T)] * which       # 镜头转的时候还停在原地的，是镜框或者自己的枪
        if weight.sum() > 8:
            out[which] &= np.tensordot(weight, every, 1) <= most * weight.sum()
        elif which is sc:
            out[sc] &= RING < 150
    return out, every


def covered(full):
    """什么都看不见：被闪了（整个屏幕发白，枪也看不见），或者人在烟里（整个屏幕一个颜色）"""
    v = full[:, 24:230:2, 120:476:2].reshape(len(full), -1, 3)
    white = np.percentile(v.min(-1), 3, axis=1) > 77
    low, high = np.percentile(v.astype(np.float32).mean(-1), [4, 96], axis=1)
    return white | (high - low < 32)


# ---------------------------------------------------------------- 方框：[左, 上, 右, 下]
def pieces(mask):
    """连在一起的红色像素：[(多少个, 方框)]"""
    cells = mask.reshape(H // 3, 3, W // 3, 3).sum((1, 3))
    todo, out = {(int(y), int(x)) for y, x in zip(*np.where(cells))}, []
    while todo:
        found = [todo.pop()]
        for y, x in found:                                   # found 一边看一边变长
            for q in [(y + i, x + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]:
                if q in todo:
                    todo.remove(q)
                    found.append(q)
        y, x = np.array(found).T
        out.append((int(cells[y, x].sum()), np.array([x.min() * 3, y.min() * 3, x.max() * 3 + 2, y.max() * 3 + 2.])))
    return [p for p in out if p[0] >= 2]


def touch(a, b, dx, dy):
    return a[0] <= b[2] + dx and a[2] >= b[0] - dx and a[1] <= b[3] + dy and a[3] >= b[1] - dy


def around(boxes):
    b = np.array(boxes)
    return np.r_[b[:, :2].min(0), b[:, 2:].max(0)]


def gather(found, near=9):
    """轮廓断成几截的拼回去"""
    out = []
    for n, b in found:
        same = [p for p in out if touch(p[1], b, near, near)]
        while same:                                          # 拼起来以后变大了，可能又碰到别的
            out = [p for p in out if not any(p is q for q in same)]
            n, b = n + sum(p[0] for p in same), around([b] + [p[1] for p in same])
            same = [p for p in out if touch(p[1], b, near, near)]
        out.append((n, b))
    return out


def moved(b, turn):
    """后一张图里在 b，镜头转了 turn 度，那么前一张图里应该在哪儿"""
    c = np.array([CX, CY, CX, CY])
    return c + FOCAL * np.tan(np.clip(np.arctan((b - c) / FOCAL) + np.radians(np.r_[turn, turn]), -1.2, 1.2))


def shrunk(b, times):
    """关掉狙击镜以后，同一个人小了多少、离中间近了多少"""
    c = np.array([CX, CY, CX, CY])
    return c + (b - c) * times


def person(b, w, h):
    """像不像同一个人：竖着的，没有突然变宽变大（躲在墙后面只露出一点可以）"""
    a, t = b[2] - b[0] + 1, b[3] - b[1] + 1
    return t >= .75 * a and a <= 1.7 * w + 8 and .3 * h - 3 <= t <= 2.1 * h + 8


def expected(mask, found, q, reach, w, h):
    """在应该出现的位置 q 附近找他。找不到返回 None"""
    near = [(n, b) for n, b in found if touch(b, q, 4 + reach, 5 + reach)]
    if sum(n for n, _ in near) < 3:
        return None
    b = around([b for _, b in near])
    if person(b, w, h):
        return b
    x0, y0 = np.maximum(b[:2], q[:2] - [4, 5]).clip(0).astype(int)       # 和别的红东西连在一起了，只看他那一块
    x1, y1 = np.minimum(b[2:], q[2:] + [4, 5]).astype(int)
    y, x = np.where(mask[y0:y1 + 1, x0:x1 + 1])
    b = np.array([x0 + x.min(), y0 + y.min(), x0 + x.max(), y0 + y.max()], float) if len(x) >= 3 else None
    return b if b is not None and person(b, w, h) else None


def outline(mask, every, b):
    """方框里的红色有多少是细线：人的轮廓是，一大块红色的东西只剩下零碎的边"""
    (x0, y0), (x1, y1) = b[:2].clip(0).astype(int), b[2:].astype(int) + 1
    return mask[y0:y1, x0:x1].sum() / max(float(every[y0:y1, x0:x1].sum()), 1)


# ---------------------------------------------------------------- 往回找
def follow(masks, every, full, turned, sc, shot):
    """从开枪往回找，返回 {第几张图: 他的方框}。turned[i] 是第 i 张到第 i+1 张镜头转了多少度"""
    out, box = {}, None
    for i in range(shot - 1, max(-1, shot - 9), -1):         # 开枪时他就在准星上
        near = [(n, b) for n, b in pieces(masks[i]) if touch(b, [CX, CY, CX, CY], 14, 18)]
        if sum(n for n, _ in near) >= 4:
            box = around([b for _, b in near])
            break
    if box is None:
        return out
    out[i] = box
    sizes, clear, lost, patience = [box[2:] - box[:2] + 1], [outline(masks[i], every[i], box)], 0, 5
    for i in range(i - 1, -1, -1):
        w, h = np.maximum(np.median(sizes[-9:], 0), [6, 9])
        opening = sc[i + 1] and not sc[i]                    # 往回看，从这里起还没开镜：人变小，中间还隔着开镜的动作
        if opening:
            box, w, h, patience = shrunk(box, .4), w * .4, h * .4, 24
            sizes = [np.array([w, h])]
        q, jumped = moved(box, turned[i]), False
        far = .3 * FOCAL * np.radians(np.hypot(*turned[i])) + min(lost, 8)
        found = pieces(masks[i])
        new = expected(masks[i], found, q, far, w, h)
        if new is None and opening:
            new = expected(masks[i], found, shrunk(q, .5), far, w, h)
        if new is None and lost < 3:                         # 一下甩得太远，量不出转了多少：看哪儿有一个差不多的人
            change = np.abs(full[i + 1][40:230, 125:350].astype(np.int16) - full[i][40:230, 125:350]).mean()
            far = [(float(np.hypot(*(b[:2] + b[2:] - q[:2] - q[2:]) / 2)), k, b) for k, (n, b) in
                   enumerate(found + gather(found)) if n >= 5 and person(b, w, h) and b[3] - b[1] >= .45 * h]
            if far and min(far)[0] < (170 if change > 9 and patience == 5 else 26):
                new, jumped = min(far)[2], True
        if new is not None:
            c = outline(masks[i], every[i], new)
            if (lost or jumped or patience > 5) and c < min(.5, np.median(clear[-9:]) * (.55 if jumped else .7)):
                new = None                                   # 跟丢过，又找到的不是他
        if new is None:
            box, lost = q, lost + 1
            if lost > patience or box[2] < -20 or box[0] > W + 20 or box[3] < -20 or box[1] > H + 20:
                break
        else:
            box, lost, patience, out[i] = new, 0, 5, new
            sizes.append(box[2:] - box[:2] + 1)
            clear.append(c)
    return out


def speed(times, edges):
    """方框四条边在世界里每秒移动几度。人从墙后面走出来时，只有前面那条边在动，所以取快的那条"""
    use = times >= times[-1] - .4
    t, e = times[use], edges[use]
    if len(t) < 4:
        return 0.0
    a, b = np.triu_indices(len(t), 2 if len(t) > 5 else 1)
    v = np.median((e[b] - e[a]) / (t[b] - t[a])[:, None], 0)
    side = max(v[0], v[2], key=abs)
    up = min(v[1], v[3], key=abs)                            # 上下反过来取慢的：蹲下、露出脚都会让一条边动
    return float(np.hypot(side, up))


def study(times, frames, shot_time):
    """frames 是击杀前后每秒 60 张的拼图（reader.KILL），shot_time 是开枪的时间。返回 Foe"""
    aim = np.stack([reader.part(f, reader.KILL, "aim") for f in frames])
    full = np.stack([reader.part(f, reader.KILL, "full") for f in frames])
    shot = int(np.abs(np.array(times) - shot_time).argmin())
    turned = moves.turns(full)
    sc = steady(scoped(aim), shot)
    out = follow(*reds(aim, full, sc, turned), full, turned, sc, shot)
    blank = [i for i in range(2, shot) if covered(full[i - 2:i + 1]).all()]
    blind = (shot - blank[-1]) / 60.0 if blank else None
    if not out:
        return Foe(0.0, 0.0, 0.0, 0.0, blind)
    idx = np.array(sorted(out))
    view = np.vstack([[0, 0], np.cumsum(turned, 0)])
    c = np.array([CX, CY, CX, CY])
    edges = np.degrees(np.arctan((np.array([out[i] for i in idx]) - c) / FOCAL))
    w, h = np.median((edges[:, 2:] - edges[:, :2])[-8:], 0)
    return Foe((shot - idx[0]) / 60.0, float(np.hypot(*(view[shot - 1] - view[idx[0]]))),
               speed(idx / 60.0, edges + np.hstack([view[idx]] * 2)), float(max(min(w, h / 2), 1.0)), blind)
