# -*- coding: utf-8 -*-
"""现做假录像给测试用：画面是测试图案，右上角按时间表画击杀提示，顶上画比分。
仓库里不放任何真的游戏录像。"""
import os
import re
import subprocess

import numpy as np

from clipper import ffmpeg

YELLOW, TEAL, RED = (232, 216, 96), (60, 180, 160), (255, 92, 84)


def _ff(args, data=None):
    p = subprocess.run([ffmpeg.exe(), "-hide_banner", "-v", "error", "-y"] + args, input=data,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-800:]
    return p.stdout


def _png(path, rgba):
    h, w = rgba.shape[:2]
    _ff(["-f", "rawvideo", "-pix_fmt", "rgba", "-s", "%dx%d" % (w, h), "-i", "-", "-frames:v", "1", path],
        rgba.astype(np.uint8).tobytes())


def feed_row(seed, mine=True):
    """一行击杀提示，34 x 420 像素（1080p）：头像、青绿色的一半、红色的一半、对方头像"""
    rng = np.random.default_rng(seed)
    a = np.zeros((34, 420, 4))
    a[..., 3] = 255
    a[:, :250, :3] = TEAL
    a[:, 250:, :3] = RED
    face = rng.integers(0, 255, (6, 8, 1)) * np.ones(3)
    a[2:32, 370:418, :3] = np.kron(face, np.ones((5, 6, 1)))        # 对方头像，每次都不一样
    name = rng.integers(0, 2, (1, 9, 1)) * 255 * np.ones(3)
    a[10:24, 270:360, :3] = np.maximum(a[10:24, 270:360, :3], np.kron(name, np.ones((14, 10, 1))))
    if mine:
        a[:, :56, :3] = YELLOW
        a[4:30, 6:50, :3] = 90
        a[:2, :250, :3] = a[32:, :250, :3] = YELLOW
        a[:2, 250:, :3] = a[32:, 250:, :3] = YELLOW
    return a


def digit(n):
    """一个比分数字，30 x 24 像素"""
    on = ["abcdef", "bc", "abged", "abgcd", "fgbc", "afgcd", "afgedc", "abc", "abcdefg", "abcdfg"][n]
    a = np.zeros((30, 24, 4))
    for s, (y0, y1, x0, x1) in dict(a=(0, 4, 2, 22), g=(13, 17, 2, 22), d=(26, 30, 2, 22), f=(0, 15, 0, 5),
                                    b=(0, 15, 19, 24), e=(15, 30, 0, 5), c=(15, 30, 19, 24)).items():
        if s in on:
            a[y0:y1, x0:x1] = 255
    return a


def recording(path, seconds=30, kills=(), others=(), scores=((0, 3),), codec="libx264", gop=.25, fps=16):
    """做一个假录像。kills / others: 自己 / 队友击杀的时间；scores: [(从几秒起, 左边比分)]"""
    work = os.path.dirname(path)
    args, chain, last, n = [], [], "base", 0
    events = sorted([(t, True) for t in kills] + [(t, False) for t in others])

    def put(img, x, y, t0, t1):
        nonlocal last, n
        f = os.path.join(work, "o%d_%d.png" % (abs(hash(path)) % 10 ** 6, n))
        _png(f, img)
        args.extend(["-loop", "1", "-framerate", str(fps), "-t", str(seconds), "-i", f])
        chain.append("[%s][%d:v]overlay=%d:%d:enable='between(t,%.3f,%.3f)'[o%d]" % (
            last, n + 1, x, y, t0, t1 - .001, n))
        last, n = "o%d" % n, n + 1
    for i, (t, mine) in enumerate(events):       # 每条显示 6 秒，前面的消失后往上顶
        row_img, marks = feed_row(100 + i, mine), sorted({t, t + 6} | {
            u + 6 for u, _ in events[:i] if t < u + 6 < t + 6})
        for a, b in zip(marks, marks[1:]):
            above = sum(1 for u, _ in events[:i] if u + 6 > a + 1e-6)
            put(row_img, 1900 - 420, 96 + 39 * above, a, b)
    for (t, s), nxt in zip(scores, list(scores[1:]) + [(seconds + 1, 0)]):
        put(digit(s), 812, 38, t, nxt[0])
        put(digit(1), 1088, 38, t, nxt[0])
    g = max(1, int(round(gop * fps)))
    speed = ["-preset", "ultrafast", "-crf", "20", "-bf", "0", "-sc_threshold", "0", "-slices", "2"] \
        if codec == "libx264" else ["-preset", "12", "-crf", "40"]
    rng = np.random.default_rng(1)               # 背景：慢慢移动的杂色方块，像真画面一样横竖都有细节
    back = np.kron(rng.integers(40, 170, (54, 96, 1)) * np.array([1, .9, .8]), np.ones((20, 20, 1)))
    _png(os.path.join(work, "back.png"), np.dstack([back, np.full((1080, 1920), 255)]))
    fc = "[0:v]scroll=h=0.002:v=0.0011[base]" + "".join(";" + c for c in chain)
    _ff(["-loop", "1", "-framerate", str(fps), "-t", str(seconds), "-i", os.path.join(work, "back.png")] + args +
        ["-f", "lavfi", "-t", str(seconds), "-i", "sine=440:r=48000", "-filter_complex", fc,
         "-map", "[%s]" % last, "-map", "%d:a" % (n + 1), "-c:v", codec] + speed +
        ["-g", str(g), "-keyint_min", str(g), "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", str(seconds), path])
    return path


def damage(path, until, since=0.0):
    """把 since 到 until 秒弄坏，坏法和真的 ShadowPlay 录像一样：数据本身是真的，但每个数据包的
    边界错开了，所以每包先是上一帧的后半截，再是下一帧的前半截，长度都合法。"""
    log = subprocess.run([ffmpeg.exe(), "-hide_banner", "-v", "trace", "-i", path], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE).stderr.decode("utf-8", "replace")
    k = int(re.search(r"Stream #0:0.*?, 1/(\d+): Video", log).group(1))      # 每秒多少个时间单位
    data = bytearray(open(path, "rb").read())
    packs = [(int(o, 16), int(n)) for o, t, n in re.findall(
        r"AVIndex stream 0, sample \d+, offset ([0-9a-f]+), dts (-?\d+), size (\d+)", log)
        if since <= int(t) / k < until]
    code, flow = b"\0\0\0\1", bytearray()
    for off, size in packs:                              # 把长度换成起始码，连成一整条
        q = off
        while q < off + size:
            n = int.from_bytes(data[q:q + 4], "big")
            flow += code + data[q + 4:q + 4 + n]
            q += 4 + n
    at = int(packs[0][1] * .4)                           # 从第一帧的 40% 处开始重新切
    for off, size in packs:
        piece = bytes(flow[at:at + size - 4]).ljust(size - 4, b"\x55")
        at += size
        out = b"".join(len(x).to_bytes(4, "big") + x for x in piece.split(code) if x)
        data[off:off + size] = out[:size].ljust(size, b"\0")
    with open(path, "wb") as f:
        f.write(data)
    return path
