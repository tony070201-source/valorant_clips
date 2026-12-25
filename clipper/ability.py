# -*- coding: utf-8 -*-
"""放技能：手上拿的是不是当武器用的大招，还有平时什么时候在放技能。

当武器用的大招是 Jett 的飞刀、Neon 的大招、Chamber 的大狙。

看子弹那一角：飞刀和 Neon 的大招有自己的图标，Chamber 的备弹一直是 0。这几样的位置都是固定的。
知道从什么时候拿出来、什么时候用完，用它打死人的那一处就能把整个大招留下来（留到哪里见 pick.whole）。

别的技能看两个地方。屏幕最下面那一排：图标底下各有一条，还能用几次就有几格是绿的，放出去一次就灰一格。
屏幕右边那一列武器：换了手上的东西就会出来几秒，拿着哪样哪样是亮的，刀在最上面；一样都不亮，手上就是在放技能、
下包或者拆包。正在放的时候不剪，动画和声音才不会断在半路（见 cutter.calm）。
"""
import numpy as np

from .shapes import SHAPES, unit

# 图案左上角在子弹那一块（160 x 60）的哪里 (y, x)，多像才算。真的都在 .6 以上，飞刀和 Neon 的别的都在 .5 以下；
# Chamber 的只是普通子弹图标加一个 0，别的数字也有点像，所以要严一点
AT = {"knife": (20, 90, .6), "overdrive": (20, 107, .6), "tour de force": (20, 90, .75)}
# 四个技能底下那一条，在整屏小图（320 x 180）里各从第几列到第几列；在第几行；紧挨着上面和下面的是第几行
BARS, ROWS, AROUND = ((126, 138), (144, 156), (163, 175), (182, 194)), slice(173, 176), (171, 178)
RAISED, OVER = .75, 1.5     # 灰掉一格以前多久手就抬起来了，灰掉以后多久才放完、手收回去。量过的都在这以内
BACK = 5.0                  # 这么多秒里又绿回来了，就不是放出去的
# 右边那一列武器在整屏小图里的 (行, 列)；刀的图标、最右边那条线从这里面的第几行、第几列开始；
# 手枪和长枪的图标在这里面的 (行, 列)，什么枪都有，样子不一定，只看亮不亮
LIST, KNIFE, LINE = (slice(92, 154), slice(266, 316)), (17, 17), (18, 42)
GUNS = (slice(32, 40), slice(28, 42)), (slice(46, 54), slice(14, 42))
FLAT = {name: a - a.mean() for name, a in SHAPES["list"]}
HIDDEN = 4.0                # 那一列大约出来 4 秒，拆包要 7 秒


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


def busy(cast, held):
    """手上正忙着、不要剪在里面的几段：cast 是放技能、换弹的，加上飞刀和 Neon 的大招拿在手上的时候。
    Chamber 的大狙和平时拿着狙一样，不算"""
    return cast + [[a - RAISED, b + RAISED] for name, a, b in held if name != "tour de force"]


def alike(grey, name, at):
    """那个位置上的图案：(比旁边亮多少, 有多像)"""
    u, (y, x) = FLAT[name], at
    v = grey[y:y + u.shape[0], x:x + u.shape[1]]
    v = v - v.mean()
    both = float((u * v).sum())
    return both / (u * u).sum(), both / np.linalg.norm(u) / (np.linalg.norm(v) + 20)


def hands(full):
    """看整屏小图右边那一列武器，手上是什么：knife 是刀；busy 是哪样都不亮，在放技能、下包或者拆包。
    拿着枪、那一列没出来的，是空的"""
    grey = full[LIST].min(-1).astype(np.float32)
    bright, knife = alike(grey, "knife", KNIFE)
    if bright > 60 and knife > .5:
        return "knife"
    faint = bright > 5 and knife > .3 and alike(grey, "line", LINE)[1] > .45          # 那一列出来了，刀是暗的
    return "busy" if faint and all(np.subtract(*np.percentile(grey[at], (93, 40))) < 60 for at in GUNS) else ""


def charges(full):
    """整屏小图里，四个技能底下那一条各有多少是绿的，0 到 1。后面的景物也是绿的就看不出来，是 None"""
    r, g, b = np.moveaxis(full.astype(np.float32), -1, 0)
    green, out = np.clip((g - r) / 90, 0, 1) * (g > 90) * (g >= b - 8), []
    for x, y in BARS:
        across = green[:, x:y].mean(1)
        out.append(None if max(across[list(AROUND)]) > .35 else float(across[ROWS].max()))
    return out


def occupied(times, left, hand):
    """手上既没有枪也没有刀的几段 [[从, 到]]：在放技能、下包或者拆包。left 是每个时间的子弹数，没拿着枪是 None；
    hand 是每个时间的 hands，一闪而过的不算。右边那一列几秒就自己收起来了，手上多半还在忙，所以算到又看见枪或者刀为止，
    一直没看见的最多再算 HIDDEN 秒"""
    out, seen = [], []
    for t, n, h in [*zip(times, left, hand), (times[-1], 0, "")] if len(times) else ():
        if seen and (n is not None or h == "knife" or t - seen[-1] > HIDDEN):
            out += [[seen[0] - .25, min(t, seen[-1] + HIDDEN)]] if seen[-1] - seen[0] > .4 else []
            seen = []
        if h == "busy":
            seen.append(t)
    return [[round(float(a), 2), round(float(b), 2)] for a, b in out]


def casting(times, bars, left, hand):
    """技能一放出去就灰了一格的：[[从, 到]]。bars 是每个时间的 charges，left 和 hand 见 occupied。

    哪一条灰了一格，就是那一刻放出去的；正在变的一两张图里灰了多少不一定。没多久又绿了的、几条一起不见的，
    是被计分板或者买枪的画面挡住了，要不然就是换到了队友的视角。
    有的技能要先拿在手上瞄准，那时枪早就收起来了，从收起来算起。拿着刀在跑的不算。"""
    used, out = [], []
    for bar in zip(*bars):
        ok = [i for i, x in enumerate(bar) if x is not None]
        t, x, i = np.array([times[k] for k in ok]), np.array([bar[k] for k in ok]), 3
        while i < len(t) - 2:
            for j in range(i, min(i + 3, len(t) - 2)):       # 第 i 张开始变，第 j 张变完了
                was, half, now = x[i - 3:i], x[i:j], x[j:j + 3]
                if min(was) - max(now) > .2 and max(np.ptp(was), np.ptp(now)) < .15 and t[j] - t[i - 1] < 1.1 and \
                        all(half < min(was) - .05) and \
                        np.mean(x[j:][t[j:] < t[j] + BACK] < max(now) + .1) > .7:
                    used.append((ok[i], ok[j]))
                    i = j
                    break
            i += 1
    for i, j in sorted(used):
        a, b = times[i], times[j]
        while i and left[i - 1] is None and hand[i - 1] != "knife" and a - times[i - 1] < 6:
            i -= 1
        i = next((k for k in range(i, j) if hand[k] == "busy"), i)      # 刀拿久了，右边那一列早就收起来了；一换成技能又会出来
        if sum(abs(times[x] - a) < .3 or abs(times[y] - b) < .3 for x, y in used) == 1:
            out.append([round(float(min(times[i] - .25, a - RAISED)), 2), round(float(b + OVER), 2)])
    return out
