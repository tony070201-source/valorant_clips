# -*- coding: utf-8 -*-
"""剪：定剪切点，原画质拼接，再检查成品。"""
import os
import uuid

import numpy as np

from . import files
from .ffmpeg import run

# 默认留几秒，可以在 local_config.json 里改
TIMING = {
    "before": 6.0,         # 每次击杀前
    "after": 5.5,          # 每次击杀后
    "last": 6.0,           # 最后一杀后面（ACE / CLUTCH 字样）
    "join": 10.0,          # 两段之间空着超过这个秒数才剪掉中间，不然一直连着
    "short_before": 3.0,   # 只有一杀的甩枪、one tap：击杀前
    "short_after": 2.0,    # 击杀后
}


def around(kills, t, short, changes, damaged):
    """一处高光（几次击杀的时间）要留下的几段 [[从, 到]]，还没对齐关键帧"""
    kills = [k for k in kills if not any(x < k < y for x, y in damaged)]     # 坏画面里的没法剪
    if not kills:
        return []
    last = kills[-1]
    before, after = (t["short_before"], t["short_after"]) if short else (t["before"], t["after"])
    stop = last + (after if short else t["last"])
    for c in () if short else changes:                     # 赢下回合的画面也留住
        if last - 3 < c <= last + 15:
            stop = max(stop, c + 3.5)
    segs = []
    for k in kills:
        a, b = k - before, stop if k == last else k + after
        for x, y in damaged:
            if y <= k:
                a = max(a, y)
            elif x >= k:
                b = min(b, x)
        apart = any(segs and segs[-1][1] <= x + .1 and y - .1 <= a for x, y in damaged)
        if segs and a - segs[-1][1] < t["join"] and not apart:
            segs[-1][1] = max(b, segs[-1][1])
        else:
            segs.append([a, b])
    return segs


def segments(scenes, keys, end, changes=(), damaged=(), timing=TIMING):
    """把要剪的几处变成要留下的几段 [[从, 到]]，头尾落在关键帧上。
    scenes: [(几次击杀的时间, 是不是短的)]；keys 是可以下刀的关键帧；damaged 是画面坏掉的几段，绕开。"""
    if not len(keys):
        return []
    rough = sorted(s for kills, short in scenes for s in around(kills, timing, short, changes, damaged))
    segs = []
    for a, b in rough:                                      # 几处挨在一起、有重叠的并成一段
        if segs and a <= segs[-1][1]:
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
