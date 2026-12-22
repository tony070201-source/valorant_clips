# -*- coding: utf-8 -*-
"""剪：定剪切点，原画质拼接，再检查成品。"""
import os
import uuid

import numpy as np

from . import files
from .ffmpeg import run

PRE = 6.0            # 每次击杀前留几秒
POST = 5.5           # 每次击杀后留几秒
TAIL = 6.0           # 最后一杀后面留几秒（ACE / CLUTCH 字样）
JOIN = 10.0          # 两段之间空着超过这个秒数才剪掉中间，不然一直连着


def segments(kills, keys, end, changes=(), damaged=()):
    """把击杀时间变成要留下的几段 [[从, 到]]。
    keys 是可以下刀的关键帧；damaged 是画面坏掉的几段，剪的时候绕开。"""
    kills = [k for k in kills if not any(x < k < y for x, y in damaged)]     # 坏画面里的没法剪
    if not kills or not len(keys):
        return []
    last = kills[-1]
    stop = last + TAIL
    for c in changes:                                      # 赢下回合的画面也留住
        if last - 3 < c <= last + 15:
            stop = max(stop, c + 3.5)
    segs = []
    for k in kills:
        a, b = k - PRE, stop if k == last else k + POST
        for x, y in damaged:
            if y <= k:
                a = max(a, y)
            elif x >= k:
                b = min(b, x)
        apart = any(segs and segs[-1][1] <= x + .1 and y - .1 <= a for x, y in damaged)
        if segs and a - segs[-1][1] < JOIN and not apart:
            segs[-1][1] = max(b, segs[-1][1])
        else:
            segs.append([a, b])
    keys, out = np.asarray(keys), []
    for a, b in segs:
        a = max(a, keys[0])
        a = float(keys[keys <= a + 1e-6][-1])               # 起点必须落在关键帧上
        b = min(b, end)
        nxt = keys[keys >= b]
        if len(nxt) and nxt[0] - b <= 2.2:                  # 终点也尽量落在关键帧上，接口更干净
            b = float(nxt[0])
        if out and a <= out[-1][1] + .3:
            out[-1][1] = max(b, out[-1][1])
        elif b - a > .8:
            out.append([a, b])
    return out


def cut(path, segs, dst, keys, dts, work):
    """原画质拼接：不解码、不重新编码。

    切点用解码时间算，并把每段的显示时间首尾对齐，接口处不重叠、不卡顿。
    先写到 work 文件夹（不在网盘同步范围内），写完再改名过去。"""
    keys, dts = np.asarray(keys), np.asarray(dts)

    def dec(t):
        i = int(np.abs(keys - t).argmin())
        return float(t - (keys[i] - dts[i]))
    ins = [max(dec(a), 0.0) for a, _ in segs]
    outs = [dec(b) for _, b in segs]
    if not segs or any(y - x < .1 for x, y in zip(ins, outs)):
        raise RuntimeError("剪切点不对：%s" % [(round(x, 2), round(y, 2)) for x, y in zip(ins, outs)])
    name = uuid.uuid4().hex
    tmp, lst = os.path.join(work, name + ".part"), os.path.join(work, name + ".list")
    q = os.path.abspath(path).replace("\\", "/").replace("'", "'\\''")
    lead = [a - x for (a, _), x in zip(segs, ins)]
    lead.append(lead[-1])
    try:
        with open(lst, "w", encoding="utf-8") as f:
            f.write("ffconcat version 1.0\n")
            for i, (a, b) in enumerate(segs):
                f.write("file 'file:%s'\ninpoint %.6f\noutpoint %.6f\nduration %.6f\n" % (
                    q, ins[i] + .001, outs[i] - .001, b - a + lead[i] - lead[i + 1]))
        rc, _, err = run(["-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
                          "-map", "0:v:0", "-map", "0:a?", "-c", "copy",
                          "-avoid_negative_ts", "make_zero", "-f", "mp4", tmp], timeout=3600)
        if rc or not os.path.exists(tmp) or os.path.getsize(tmp) < 10000:
            raise RuntimeError("剪切失败: " + err.strip()[-300:])
        files.move(tmp, dst)
    finally:
        for f in (lst, tmp):
            if os.path.exists(f):
                files.remove(f)


def contact_sheet(clip, segs, kills, out_jpg):
    """每次击杀截一张小图拼成一排，方便检查"""
    pts, off = [.3], 0.0
    for a, b in segs:
        pts += [off + (k - a) + .9 for k in kills if a <= k <= b]
        off += b - a
    pts = (pts + [max(off - .7, .1)])[:8]
    args, fc, n = [], "", len(pts)
    for i, t in enumerate(pts):
        args += ["-ss", "%.2f" % min(t, max(off - .3, 0)), "-i", clip]
        fc += ("[%d:v:0]scale=480:270:force_original_aspect_ratio=decrease,"
               "pad=480:270:-1:-1[v%d];" % (i, i))
    fc += "".join("[v%d]" % i for i in range(n)) + "xstack=inputs=%d:fill=black:layout=%s[o]" % (
        n, "|".join("%d_%d" % (480 * (i % 4), 270 * (i // 4)) for i in range(n)))
    run(["-y", "-v", "error"] + args + ["-filter_complex", fc, "-map", "[o]", "-frames:v", "1",
                                        "-q:v", "5", out_jpg])
