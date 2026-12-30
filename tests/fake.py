# -*- coding: utf-8 -*-
"""现做假录像给测试用：画面是测试图案，右上角按时间表画击杀提示，顶上画比分。
仓库里不放任何真的游戏录像。"""
import os
import re
import subprocess

import numpy as np

from clipper import ability, ffmpeg, killfeed, score
from clipper.shapes import SHAPES

YELLOW, TEAL, RED = (232, 216, 96), (60, 180, 160), (255, 92, 84)
SHOWN = 4.75         # 一条击杀提示在屏幕上停几秒
MARK = 44            # 头像左边标“第几杀”的地方有多宽


def _ff(args, data=None):
    p = subprocess.run([ffmpeg.exe(), "-hide_banner", "-v", "error", "-y"] + args, input=data,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-800:]
    return p.stdout


def _png(path, rgba):
    h, w = rgba.shape[:2]
    _ff(["-f", "rawvideo", "-pix_fmt", "rgba", "-s", "%dx%d" % (w, h), "-i", "-", "-frames:v", "1", path],
        rgba.astype(np.uint8).tobytes())


def stamp(img, shape, right, top):
    """在 img 上画一个白色小图案（shapes.txt 里的是一半大小，放大两倍画），右边在 right"""
    a = np.kron(shape, np.ones((2, 2)))[..., None]
    at = img[top:top + a.shape[0], right - a.shape[1]:right, :3]
    at += (255 - at) * a


def feed_row(seed, mine=True, number=0, assist=False, ult=False, smear=False, gun="", headshot=False,
             wall=False, me=""):
    """一行击杀提示，34 像素高（1080p）：第几杀、头像、武器、青绿色的一半、红色的一半、对方头像。

    seed 决定对方是谁；number 是标在头像左边的本回合第几杀，从 3 开始；assist 是队友杀的、我助攻；
    ult 是对方正开着复活类大招，交界旁边有个顶天立地的圆圈；me 是自己的名字，每个字母画成一个图案，空格是空的；
    smear 是上下两边被背景的颜色糊到，1080p 的录像里常见，看着像有黄线。"""
    rng = np.random.default_rng(seed)
    long = 420 + seed * 23 % 60                                     # 名字有长有短
    a = np.zeros((34, long, 4))
    a[..., 3] = 255
    a[:, :250, :3] = TEAL
    a[:, 250:, :3] = RED
    face = rng.integers(0, 255, (6, 8, 1)) * np.ones(3)
    a[2:32, long - 50:long - 2, :3] = np.kron(face, np.ones((5, 6, 1)))      # 对方头像，每次都不一样
    name = rng.integers(0, 2, (1, 9, 1)) * 255 * np.ones(3)
    a[10:24, long - 150:long - 60, :3] = np.maximum(RED, np.kron(name, np.ones((14, 10, 1))))
    if mine:
        a[:, :56, :3] = YELLOW
        a[4:30, 6:50, :3] = 90
        a[:2, :, :3] = a[32:, :, :3] = YELLOW
        for i, c in enumerate(me):
            rng = np.random.default_rng(ord(c))
            letter = rng.random((5, 3)) < .4
            letter[rng.integers(5), [0, 2]] = True                  # 左边右边都要有一点，不然看不出是几个字
            x = 71 + 8 * i - 4 * me[:i].count(" ")                  # 空格窄一点
            at = a[11:21, x:x + 6, :3]
            at += (255 - at) * np.kron(letter * (c != " "), np.ones((2, 2)))[..., None]
    else:
        a[4:30, 6:50, :3] = 90
        a[4:14, 10:46, :3] = YELLOW                                 # 队友的角色是黄头发
    at = 250 - 8
    for name, there in (("headshot", headshot), ("wall", wall)):    # 交界左边依次是爆头、穿墙、武器
        if there:
            shape = dict(SHAPES["icon"])[name]
            stamp(a, shape, at, 17 - shape.shape[0])
            at -= 34
    if gun:
        shape = dict(SHAPES["gun"])[gun]
        stamp(a, shape, at, 17 - shape.shape[0])
    if smear:
        a[:2, :, :3] = a[32:, :, :3] = (150, 170, 110)
    if ult:
        a[:, 252:266, :3] = 255
    left = np.zeros((34, MARK, 4))
    if assist:                                                      # 我的小头像，也有一圈黄边
        left[0:16, 14:42] = YELLOW + (255,)
        left[2:14, 16:40, :3] = 90
    if number:
        m = next(a for n, a in killfeed.NUMERALS if n == number)
        left[8:, 10:] = TEAL + (255,)
        at = left[19:19 + m.shape[0], MARK - 5 - m.shape[1]:MARK - 5, :3]
        at += (255 - at) * m[..., None]
    return np.concatenate([left, a], 1)


def fall_row(seed, ring=False, without=""):
    """自己被打死的那一行：左边是红的，右边是绿的，最右边是自己的头像，绿的那一截有一圈黄边。
    ring 是在大招里倒下、还会站起来，交界那里有个顶天立地的圆圈；without 是少画一样，看还认不认"""
    a = np.zeros((34, 480, 4))
    a[..., 3] = 255
    a[:, :300, :3], a[:, 300:, :3] = RED, TEAL
    a[2:32, 2:50, :3] = np.kron(np.random.default_rng(seed).integers(0, 255, (6, 8, 1)) * np.ones(3), np.ones((5, 6, 1)))
    if without != "lines":
        a[:2, 300:, :3] = a[32:, 300:, :3] = YELLOW
    if without != "frame":
        a[:, 424:, :3] = YELLOW
    a[4:30, 430:474, :3] = 90
    if without == "red":                                       # 整行都有黄边，可是左边不是红的
        a[2:32, 50:300, :3], a[:2, :300, :3], a[32:, :300, :3] = 90, YELLOW, YELLOW
    if ring:
        a[:, 292:312, :3] = 255
    return a


def feed(rows, seed=0, stats=False):
    """右上角 720 x 280 的一张图。rows: [(第几行, feed_row 画的一行)]。
    stats 是打开了统计图，第四行往下会被它盖住一部分。"""
    rng = np.random.default_rng(seed)
    out = np.kron(rng.integers(40, 170, (14, 36, 1)) * np.array([1, .9, .8]), np.ones((20, 20, 1)))
    for slot, r in rows:
        at = out[4 + 39 * slot:38 + 39 * slot, 720 - r.shape[1]:]
        at += (r[..., :3] - at) * r[..., 3:] / 255
    if stats:
        text = np.random.default_rng(99).integers(0, 2, (3, 29, 1)) * 255 * np.ones(3)
        out[127:139, 584:700] = np.maximum(out[127:139, 584:700], np.kron(text, np.ones((4, 4, 1))))
        out[141:143, 583:701] = out[182:184, 583:701] = 255        # 图表的方框
        out[141:184, 583:585] = out[141:184, 699:701] = 255
    return out.astype(np.uint8)


def ammo(n):
    """屏幕下方的子弹数那一块，160 x 60"""
    a, right = np.full((60, 160, 3), 70.0), 84
    for d in reversed(str(n)):
        one = d == "1"                                     # 1 比别的数字窄
        stamp(a, dict(SHAPES["digit"])[d], right + 2 - 6 * one, 12)
        right -= 30 if one else 24
    return a


def corner(name):
    """拿着大招时子弹那一块的样子，160 x 60"""
    a, shape, (y, x, _) = np.full((60, 160, 3), 70.0), dict(SHAPES["held"])[name], ability.AT[name]
    at = a[y:y + shape.shape[0], x:x + shape.shape[1]]
    at += (255 - at) * shape[..., None]
    return a


def reserve(n):
    """普通的枪，三颗子弹的图标和备弹数，160 x 60。备弹数比左边的子弹数小一圈"""
    a, x = corner("tour de force"), 115
    a[:, 113:] = 70
    for d in str(n):
        shape = dict(SHAPES["digit"])[d]
        ys, xs = np.where(shape > .3)
        shape = shape[np.linspace(ys.min(), ys.max(), 14).round().astype(int)][
            :, np.linspace(xs.min(), xs.max(), 4 if d == "1" else 9).round().astype(int)]
        at = a[23:37, x:x + shape.shape[1]]
        at += (255 - at) * shape[..., None]
        x += shape.shape[1] + 2
    return a


def gun(n, m):
    """拿着枪时子弹那一块：n 发在枪里，备弹 m 发"""
    return np.maximum(ammo(n), reserve(m))


def abilities(left, size=1):
    """屏幕最下面的四个技能：图标底下各有一条，left 是各剩几成，剩的是绿的，用掉的是灰的。
    320 x 180 的整屏小图最下面 18 行，size 是放大几倍；带透明度，条子以外的地方是透明的"""
    a = np.zeros((18, 320, 4))
    for n, (x, y) in zip(left, ability.BARS):
        a[2:8, x + 3:y - 3] = (235, 235, 235, 255)                 # 图标
        a[11:14, x:y] = (90, 95, 100, 255)
        a[11:14, x:x + int(round(n * (y - x))), :3] = TEAL
    return np.kron(a, np.ones((size, size, 1)))


def weapons(lit="", size=1):
    """屏幕右边那一列武器：刀、手枪、长枪和最右边一条线。lit 是手上拿着哪样，那样是亮的，别的都暗；空的就是哪样都没拿。
    整屏小图里的那一块（ability.LIST），size 是放大几倍；带透明度"""
    a = np.zeros((62, 50, 4))
    a[..., :3] = 255
    for name, shape, (y, x) in [(n, s, getattr(ability, n.upper())) for n, s in SHAPES["list"]] + [
            ("pistol", np.ones((4, 9)), (34, 31)), ("rifle", np.ones((3, 24)), (48, 16))]:
        a[y:y + shape.shape[0], x:x + shape.shape[1], 3] = shape * (230 if name == lit else 60)
    return np.kron(a, np.ones((size, size, 1)))


def portrait(seed, mine):
    """顶上的一个头像和它下面的血条，44 x 58（1080p）。自己这边的血条是白的，对方的是半透明的灰色"""
    rng = np.random.default_rng(1000 + seed)
    a = np.zeros((58, 44, 4))
    a[2:46, 2:42, :3] = np.kron(rng.integers(0, 255, (11, 10, 3)), np.ones((4, 4, 1)))
    a[2:46, 2:42, 3] = 255
    a[50:56, 2:42] = (255, 255, 255, 255) if mine else (200, 200, 200, 130)
    return a


def heads(mine, theirs, w=1920, h=1080):
    """屏幕最上面那一条 w x 110，两边各画几个活着的头像。界面的大小跟着屏幕高度走"""
    u, a = h / 1080.0, np.zeros((110, 1920, 4))
    a[34:66, 430:800] = TEAL + (150,)
    a[34:66, 1120:1490] = RED + (150,)
    for i in range(mine):
        a[24:82, 708 - 66 * i:752 - 66 * i] = portrait(i, True)
    for i in range(theirs):
        a[24:82, 1169 + 66 * i:1213 + 66 * i] = portrait(9 + i, False)
    if (w, h) == (1920, 1080):
        return a
    y, x = (np.arange(int(110 * u)) / u).astype(int), ((np.arange(w) - w / 2) / u + 960)
    out = a[y][:, np.clip(x, 0, 1919).astype(int)]
    out[:, (x < 0) | (x > 1919)] = 0
    return out


def digit(n):
    """一个比分数字，周围是透明的，32 x 36 像素"""
    return np.dstack([np.full((32, 36, 3), 255.0), score.number(n) * 255])


def timer(seconds):
    """顶上中间的计时器，0:29 这样的，白色，周围是透明的，90 x 34 像素。数字和比分是一样的字，小一号"""
    a = np.zeros((34, 90, 4))
    a[..., :3] = 255
    for c, middle in zip("%d%02d" % divmod(seconds, 60), (22, 48, 67)):
        big = dict(SHAPES["score"])[c]
        wide = round(big.shape[1] * 25 / big.shape[0])
        small = big[np.linspace(0, big.shape[0] - 1, 25).round().astype(int)][:, np.linspace(0, big.shape[1] - 1, wide).round().astype(int)]
        x = middle - wide // 2 - 2 * (c == "1")
        a[2:27, x:x + wide, 3] = np.maximum(a[2:27, x:x + wide, 3], 255 * small)
    a[11:15, 33:37, 3] = a[23:27, 33:37, 3] = 255
    return a


def sign(seed):
    """小地图上面写的地名：白字，周围是透明的，300 x 34 像素。写的不是真的字，一个 seed 是一个地方"""
    a = np.zeros((34, 300, 4))
    a[..., :3] = 255
    a[9:29, 90:210, 3] = 255 * np.kron(np.random.default_rng(seed).random((5, 30)) < .3, np.ones((4, 4)))
    return a


def speech(seconds, said, shots=()):
    """一段假声音（每秒 16000 个数）：一直有一点沙沙声；said 里的几段 [(从, 到)] 有人在说话：音调有高有低，
    一个字一个字地一响一轻；shots 是几声枪响，很响，可是没有音高"""
    t = np.arange(int(seconds * 16000)) / 16000
    rng = np.random.default_rng(3)
    out = rng.normal(0, .004, len(t))
    for a, b in said:
        on = (t >= a) & (t < b)
        pitch = 2 * np.pi * np.cumsum(150 + 40 * np.sin(4.4 * t[on])) / 16000
        out[on] += .15 * (.6 + .4 * np.sin(25 * (t[on] - a))) * sum(np.sin(k * pitch) / k for k in range(1, 12))
    for a in shots:
        on = (t >= a) & (t < a + .5)
        out[on] += rng.normal(0, .4, on.sum()) * np.exp(-9 * (t[on] - a))
    return (np.clip(out, -1, 1) * 32767).astype("<i2")


def recording(path, seconds=30, kills=(), others=(), scores=((0, 3),), codec="libx264", gop=.25, fps=16,
              shots=(), alive=(), died=(), held=(), said=(), cast=(), busy=(), filled=(), clock=(), moved=(), signs=(), **how):
    """做一个假录像。kills / others: 自己 / 队友击杀的时间；scores: [(从几秒起, 左边比分, 右边比分)]，右边不写就是 1，None 就不画；
    shots: 什么时候开了一枪；alive: [(从几秒起, 自己这边几个活着, 对方几个)]；died: 自己什么时候死的；
    held: [(哪个大招, 从, 到)] 拿在手上；said: [(从, 到)] 有人在说话；cast: [(第几个技能, 什么时候放出去)]，有的话才画技能；
    busy: [(从, 到)] 枪收起来了，手上在忙别的；filled: 什么时候换了弹，写了的话每一枪也画备弹；
    clock: [(从几秒起, 计时器从几往下数, 数几下)]；moved: 什么时候整个画面一下子换了地方；signs: [(从几秒起, 在哪个地方)]，见 sign；
    how: 用什么打的，见 feed_row"""
    work = os.path.dirname(path)
    args, chain, last, n = [], [], "base", 0
    events = sorted([(t, 1) for t in kills] + [(t, 0) for t in others] + [(t, -1) for t in died])

    def put(img, x, y, t0, t1):
        nonlocal last, n
        f = os.path.join(work, "o%d_%d.png" % (abs(hash(path)) % 10 ** 6, n))
        _png(f, img)
        args.extend(["-loop", "1", "-framerate", str(fps), "-t", str(seconds), "-i", f])
        chain.append("[%s][%d:v]overlay=%d:%d:enable='between(t,%.3f,%.3f)'[o%d]" % (
            last, n + 1, x, y, t0, t1 - .001, n))
        last, n = "o%d" % n, n + 1
    for t, later in list(zip(moved, list(moved[1:]) + [seconds + 1]))[::2]:         # 换到一个暗得多的地方，下一次再换回来
        put(np.dstack([np.kron(np.random.default_rng(2).integers(10, 60, (54, 96, 1)) * np.ones(3), np.ones((20, 20, 1))),
                       np.full((1080, 1920), 255)]), 0, 0, t, later)
    for t, left, times in clock:
        for i in range(times):
            put(timer(left - i), 915, 32, t + i, t + i + 1)
    for i, (t, mine) in enumerate(events):       # 前面的消失以后，后面的往上顶
        begin = max(s for s, *_ in scores if s <= t)
        nth = sum(1 for u in kills if begin <= u <= t)
        row_img = fall_row(100 + i) if mine < 0 else feed_row(100 + i, mine, nth if mine and nth >= 3 else 0, **how)
        marks = sorted({t, t + SHOWN} | {u + SHOWN for u, _ in events[:i] if t < u + SHOWN < t + SHOWN})
        for a, b in zip(marks, marks[1:]):
            above = sum(1 for u, _ in events[:i] if u + SHOWN > a + 1e-6)
            put(row_img, 1900 - row_img.shape[1], 96 + 39 * above, a, b)
    for (t, *both), nxt in zip(scores, list(scores[1:]) + [(seconds + 1, 0)]):
        for x, points in (806, both[0]), (1080, both[1] if len(both) > 1 else 1):
            if points is not None:
                put(digit(points), x, 36, t, nxt[0])
    for (t, mine, theirs), nxt in zip(alive, list(alive[1:]) + [(seconds + 1,)]):
        put(heads(mine, theirs), 0, 0, t, nxt[0])
    for (t, seed), nxt in zip(signs, list(signs[1:]) + [(seconds + 1,)]):
        put(sign(seed), 110, 10, t, nxt[0])
    marks = [0.0] + sorted([*shots, *filled]) + [seconds + 1]
    left, more = 26, 50
    for a, b in zip(marks, marks[1:]):
        left, more = (25, more - 25 + left) if a in filled else (left - 1, more)
        if shots:
            put(np.dstack([gun(left, more) if filled else ammo(left), np.full((60, 160), 255)]), 1240, 994, a, b)
    for a, b in busy:
        put(np.full((60, 160, 4), (70, 70, 70, 255)), 1240, 994, a, b)
        put(np.full((372, 300, 4), (90, 85, 80, 255)), 1596, 552, a, b)      # 那里站着一面墙，杂色方块上看不清
        put(weapons("", 6), 1596, 552, a, b)
    bars, marks = [1, 1, 1, 1], [0.0] + [t for _, t in sorted(cast, key=lambda c: c[1])] + [seconds + 1]
    for i, (a, b) in enumerate(zip(marks, marks[1:]) if cast else ()):
        if i:
            bars[sorted(cast, key=lambda c: c[1])[i - 1][0]] = 0
        put(abilities(bars, 6), 0, 972, a, b)
    for name, a, b in held:
        put(np.dstack([corner(name), np.full((60, 160), 255)]), 1240, 994, a, b)
    g = max(1, int(round(gop * fps)))
    speed = ["-preset", "ultrafast", "-crf", "20", "-bf", "0", "-sc_threshold", "0", "-slices", "2"] \
        if codec == "libx264" else ["-preset", "12", "-crf", "40"]
    rng = np.random.default_rng(1)               # 背景：慢慢移动的杂色方块，像真画面一样横竖都有细节
    back = np.kron(rng.integers(40, 170, (54, 96, 1)) * np.array([1, .9, .8]), np.ones((20, 20, 1)))
    _png(os.path.join(work, "back.png"), np.dstack([back, np.full((1080, 1920), 255)]))
    sound = ["-f", "lavfi", "-t", str(seconds), "-i", "sine=440:r=48000"]
    if said:
        speech(seconds, said).tofile(os.path.join(work, "said.raw"))
        sound = ["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", os.path.join(work, "said.raw")]
    fc = "[0:v]scroll=h=0.002:v=0.0011[base]" + "".join(";" + c for c in chain)
    _ff(["-loop", "1", "-framerate", str(fps), "-t", str(seconds), "-i", os.path.join(work, "back.png")] + args +
        sound + ["-filter_complex", fc,
         "-map", "[%s]" % last, "-map", "%d:a" % (n + 1), "-c:v", codec] + speed +
        ["-g", str(g), "-keyint_min", str(g), "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", str(seconds), path])
    return path


def scatter(path, dst):
    """内容不变，重新装一遍：同一刻的画面和声音在文件里前后差到将近 1 秒，真的录像就是这样存的"""
    _ff(["-i", path, "-map", "0", "-c", "copy", "-chunk_duration", "900000", dst])
    return dst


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
