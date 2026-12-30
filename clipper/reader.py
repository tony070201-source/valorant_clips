# -*- coding: utf-8 -*-
"""读录像：把整段录像每隔零点几秒取一张图，并且清楚知道哪里没读到。

ShadowPlay 的录像常见三种情况，旧版碰到就会漏掉后面整段：
  1. 开头几秒的数据是坏的，有的解码器一碰到就整个停下；
  2. AV1 录像用 CPU 只解关键帧会一张都解不出来，要用显卡；
  3. 中间偶尔有好几秒没有关键帧。
所以先从文件索引里拿到“应该有哪些关键帧”，解完逐个核对，缺哪一段就只补哪一段。
"""
import re
import time

import numpy as np

from .ffmpeg import IS_WIN, run, stream

MAX_GAP = .6         # 相邻两张图最多隔几秒，超过就补
ISLAND = 5.0         # 坏掉的地方前面，连着的好画面不到这么多秒就不算数
GRID = .25           # 补的时候每隔几秒取一张

# 画面里的几块区域，单位是 1080p 的像素：(从哪边量, x, y, 宽, 高)
AREAS = {
    "feed": ("right", -740, 92, 720, 280),       # 右上角的击杀提示
    "score": ("middle", -180, 28, 360, 44),      # 比分和倒计时
    "ammo": ("middle", 280, 995, 160, 60),       # 子弹数
    "aim": ("middle", -120, 420, 240, 240),      # 准星周围
    "place": ("left", 110, 10, 300, 34),         # 小地图上面写的地名
    "full": None,                                # 整个画面
}
# 几块区域拼成一张小图：(总宽, 总高, [(区域, 宽, 高, 放在 x, 放在 y)])
# SCAN 每零点几秒一张，KILL 是击杀前后每秒 60 张，CHECK 用来检查成品有没有花屏
CHECK = (360, 202, [("full", 360, 202, 0, 0)])
SCAN = (720, 460, [("feed", 720, 280, 0, 0), ("full", 320, 180, 0, 280),
                   ("score", 360, 44, 320, 280), ("ammo", 160, 60, 320, 324)])
KILL = (720, 580, [("feed", 720, 280, 0, 0), ("full", 480, 270, 0, 280),
                   ("aim", 240, 240, 480, 280), ("ammo", 160, 60, 480, 520)])

CPU = ["-threads", "4"]
GPU = [["-hwaccel", "cuda"], ["-hwaccel", "d3d11va"]]
_unusable = set()    # 这台电脑上用不了的显卡解码方式


def part(img, sheet, name):
    """从拼图里取出一块"""
    for n, w, h, x, y in sheet[2]:
        if n == name:
            return img[y:y + h, x:x + w]
    raise KeyError(name)


def graph(info, sheet, first="", last="format=rgb24"):
    """裁出几块区域、缩小、拼成一张图的滤镜"""
    u = info["h"] / 1080.0

    def even(v):
        return int(round(v)) // 2 * 2
    n = len(sheet[2])
    # 坏掉的帧会带着乱写的颜色信息，先统一，免得滤镜中途罢工
    out = ["[0:v:0]%ssetparams=range=%s:color_primaries=bt709:color_trc=bt709:colorspace=bt709,"
           "split=%d%s" % (first, info["range"], n, "".join("[a%d]" % i for i in range(n)))]
    for i, (name, w, h, _, _) in enumerate(sheet[2]):
        crop = ""
        if AREAS[name]:
            side, x, y, bw, bh = AREAS[name]
            x0 = dict(left=0, middle=info["w"] / 2.0, right=info["w"])[side] + x * u
            crop = "crop=%d:%d:%d:%d," % (even(bw * u), even(bh * u), max(0, even(x0)), even(y * u))
        out.append("[a%d]%sscale=%d:%d:flags=area:in_color_matrix=bt709,format=yuv444p[b%d]"
                   % (i, crop, w, h, i))
    stack = "" if n == 1 else "xstack=inputs=%d:fill=black:layout=%s," % (
        n, "|".join("%d_%d" % (x, y) for _, _, _, x, y in sheet[2]))
    out.append("%s%sshowinfo=checksum=0,%s[o]" % ("".join("[b%d]" % i for i in range(n)), stack, last))
    return ";".join(out)


# ---------------------------------------------------------------- 文件信息
def packets(path, opt, extra=(), which="v:0"):
    """不解码，只列出数据包：[(第几路, 解码时间, 显示时间, 是不是关键帧)]，单位秒。which: v:0 是画面，a:0 是声音"""
    _, out, _ = run(["-v", "error", "-copyts"] + list(opt) + ["-i", path, "-map", "0:" + which] +
                    list(extra or ["-c", "copy"]) + ["-f", "framecrc", "-"])
    tb = re.search(r"#tb 0: (\d+)/(\d+)", out)
    k = int(tb.group(1)) / int(tb.group(2)) if tb else 1.0
    rows = []
    for x in out.splitlines():
        if x and x[0] != "#":
            c = [y.strip() for y in x.split(",")]
            flag = next((int(y[2:], 16) for y in c[6:] if y.startswith("F=")), 1)
            rows.append((int(c[0]), int(c[1]) * k, int(c[2]) * k, bool(flag & 1)))
    return rows


def begins(path):
    """画面从第几秒开始。有 B 帧的录像，剪出来的成品不是从 0 开始，差百分之几秒"""
    return min((p for _, _, p, _ in packets(path, ["-t", "1"])), default=0.0)


def probe(path):
    _, _, err = run(["-i", path])
    v = re.search(r"Stream #0:\d+.*?Video: (\w+).*", err)
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    m = re.search(r"\b(\d{3,5})x(\d{3,5})\b", v.group(0)) if v else None
    if not (m and d):
        raise RuntimeError("读不出视频信息: " + err.strip()[-120:])
    fps = re.search(r"([\d.]+) fps", v.group(0))
    dur = int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3))
    # 有 B 帧时，ffmpeg 的“只读关键帧”会把时间算错一两帧，这种文件改用完整读取
    off = [p - q for _, q, p, _ in packets(path, ["-t", "1.5"])]
    end = [p for _, _, p, _ in packets(path, ["-ss", "%.2f" % max(dur - 4, 0)])]
    return dict(codec=v.group(1), w=int(m.group(1)), h=int(m.group(2)), dur=dur,
                end=max(end) if end else dur, fps=float(fps.group(1)) if fps else 0.0,
                range="pc" if "(pc" in v.group(0) else "tv",
                fast=["-discard:v", "nokey"] if off and max(off) - min(off) < .002 else [])


def key_index(path, info):
    """文件索引里的关键帧：(显示时间, 解码时间, 数据完好吗)。

    ShadowPlay 一边存一边还在录，开头那一段有时已经被新画面盖掉了：数据包的边界对不上，
    关键帧里会混进别的帧的碎片。正常的 H.264 关键帧里只有参数和完整画面，所以不解码就能认出来。
    坏掉的那段里偶尔有一两个解得出来的关键帧，可画面其实是一百秒以后的，也不能要。"""
    extra = None
    if info["codec"] == "h264":
        extra = ["-map", "0:v:0", "-c", "copy", "-bsf:v:1", "filter_units=remove_types=5-9|12"]
    rows = packets(path, info["fast"], extra)
    if extra and not rows:
        rows = packets(path, info["fast"])
    keys = sorted((p, q) for s, q, p, k in rows if s == 0 and k)
    if not keys:
        return np.zeros(0), np.zeros(0), np.zeros(0, bool)
    pts, dts = np.array(keys).T
    foreign = np.array(sorted(p for s, _, p, _ in rows if s == 1))
    ok = np.ones(len(pts), bool)
    if len(foreign):
        near = foreign[np.min(np.abs(foreign[:, None] - pts[None]), 1) < .002]   # 只看关键帧里的碎片
        for f in near:
            ok &= np.abs(pts - f) > 1.0
        i = 0
        while i < len(pts):
            j = i
            while j < len(pts) and ok[j] == ok[i]:
                j += 1
            if ok[i] and j < len(pts) and pts[j - 1] - pts[i] < ISLAND:
                ok[i:j] = False
            i = j
    return pts, dts, ok


# ---------------------------------------------------------------- 解码
def ways(info, dense):
    """按先后顺序，这个文件可以用哪几种办法解码：先显卡（4K 快一倍以上），不行再 CPU"""
    return ([w for w in GPU if w[1] not in _unusable] if IS_WIN else []) + [CPU]


def decode(path, info, sheet, way, a, b, dense, on_frame):
    """从 a 秒解到 b 秒。dense=False 只解关键帧；True 每隔 GRID 秒取一张"""
    opt = list(way)
    if not dense:
        opt += info["fast"]
        if way is CPU or not info["fast"]:
            opt += ["-skip_frame", "nokey"]
    first, limit = "", b - a + .6
    if dense:                       # 从 a 前面最近的关键帧开始解，再由滤镜掐头去尾
        first, limit = "trim=end=%.3f,fps=%g:start_time=%.4f," % (b + .3, 1 / GRID, a), b - a + 15
    n, why, tail = stream(
        ["-copyts"] + opt + ["-noaccurate_seek", "-seek_timestamp", "1", "-ss", "%.4f" % (a + .001),
                             "-t", "%.3f" % limit, "-i", path,
                             "-filter_complex", graph(info, sheet, first), "-map", "[o]",
                             "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
        sheet[:2], on_frame, idle=40, total=max(120, 4 * (b - a)))
    if n == 0 and way[0] == "-hwaccel" and any(
            "No device available" in x or "Device creation failed" in x for x in tail):
        _unusable.add(way[1])
    return n, why, tail


class Reading:
    """读一个录像的结果"""

    def __init__(self):
        self.times = []          # 收到的每张图的时间（按收到的先后）
        self.keys = self.dts = np.zeros(0)      # 可以当剪切点的关键帧
        self.start = 0.0         # 从这里开始画面是好的
        self.damaged = []        # 文件里数据本来就是坏的几段 [(从, 到)]，不含开头
        self.holes = []          # 其余始终没读到的几段 [(从, 到)]
        self.steps = []          # 试过什么办法、解出几张，方便查问题


def fetch(path, info, sheet, want, dense, take, res, stop_at):
    """把 want 里的时间点都取到。没取到的那几段换办法、对半切，再试。"""
    want = np.asarray(want, float)
    got = np.zeros(len(want), bool)
    tol = GRID * .45 if dense else .003

    def on_frame(t, img):
        i = int(np.searchsorted(want, t))
        if i == len(want) or (i and t - want[i - 1] < want[i] - t):
            i -= 1
        if abs(want[i] - t) <= tol and not got[i]:
            got[i] = True
            take(t, img)

    def missing(lo, hi):
        """lo..hi 里连着缺、而且空档太大的几段"""
        out, i = [], lo
        while i < hi:
            if got[i]:
                i += 1
                continue
            j = i
            while j < hi and not got[j]:
                j += 1
            if want[min(j, len(want) - 1)] - want[max(i - 1, 0)] > MAX_GAP:
                out.append((i, j))
            i = j
        return out

    todo = [(0, len(want), 0, 0)]              # (从, 到, 用第几种办法, 对半切过几次)
    while todo and time.monotonic() < stop_at and len(res.steps) < 60:
        lo, hi, w, halves = todo.pop(0)
        how = ways(info, dense)
        if w >= len(how):
            if halves < 4 and hi - lo >= 4:
                mid = (lo + hi) // 2
                todo[:0] = [(lo, mid, 0, halves + 1), (mid, hi, 0, halves + 1)]
            continue
        before, t0 = int(got[lo:hi].sum()), time.monotonic()
        n, why, tail = decode(path, info, sheet, how[w], want[lo], want[hi - 1], dense, on_frame)
        new = int(got[lo:hi].sum()) - before
        res.steps.append(dict(how=" ".join(how[w]), dense=dense, a=round(float(want[lo]), 2),
                              b=round(float(want[hi - 1]), 2), want=hi - lo - before, new=new, why=why,
                              sec=round(time.monotonic() - t0, 1), log=tail[-3:] if new < hi - lo - before else []))
        if new == 0:
            todo.insert(0, (lo, hi, w + 1, halves))
        else:
            todo[:0] = [(i, j, 0, halves) for i, j in missing(lo, hi)]
    return got


def moments(a, b):
    """从 a 到 b 秒，每 GRID 秒一个时间。都是 GRID 的整数倍：完整解码的时候，ffmpeg 只给得出这些时间的图"""
    return np.arange(np.ceil(a / GRID), b / GRID) * GRID


def gaps(times, start, end, skip=()):
    """start..end 之间哪几段没有图。结尾那一小段更严，最后一杀常常就在那里。
    skip 是已经知道坏掉的几段，不算。"""
    t = np.array(sorted([start] + [x for x in times if start <= x <= end] + [end]))
    return [(float(a), float(b)) for a, b in zip(t, t[1:]) if b - a > (.3 if b == end else MAX_GAP)
            and not any(x < b - .05 and y > a + .05 for x, y in skip)]


def damaged_parts(pts, ok, end):
    """把连着的坏关键帧变成几段 [(从, 到)]"""
    out, i = [], 0
    while i < len(pts):
        j = i
        while j < len(pts) and not ok[j]:
            j += 1
        if j > i:
            out.append((float(pts[i - 1]) if i else 0.0, float(pts[j]) if j < len(pts) else end))
        i = max(j, i + 1)
    return out


def read(path, info, sheet, sink, seconds=420):
    """读完整个录像，每张图调用一次 sink(时间, 图)。返回 Reading。"""
    res, stop_at = Reading(), time.monotonic() + seconds
    pts, dts, ok = key_index(path, info)

    def take(t, img):
        res.times.append(float(t))
        sink(float(t), img)

    end = info["end"]
    good = pts[ok]
    bad = damaged_parts(pts, ok, end)
    res.start = float(good[0]) if len(good) else (end if len(pts) else 0.0)
    res.damaged = [(a, b) for a, b in bad if a >= res.start]
    got = np.zeros(len(good), bool)
    if len(good) > 3 and float(np.median(np.diff(good))) <= MAX_GAP:
        got = fetch(path, info, sheet, good, False, take, res, stop_at)
        if got.any():                             # 坏掉的那段末尾，常有看着完好却解不出来的
            res.start = float(good[got][0])
    # 没有关键帧、或者怎么都解不出来的地方，把那一段完整解一遍
    spans = []
    for a, b in gaps(res.times, res.start, end, res.damaged):
        if spans and a - spans[-1][1] < 3:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    for a, b in spans:
        if len(moments(a, b)):
            fetch(path, info, sheet, moments(a, b), True, take, res, stop_at)
    res.holes = gaps(res.times, res.start, end, res.damaged)
    if len(good) and not got.any():               # 关键帧太稀，走的是完整解码：索引里的关键帧照样能用来剪
        got[:] = True
    res.keys, res.dts = good[got], dts[ok][got]
    return res


# ---------------------------------------------------------------- 花屏
def broken(thumb):
    """这张缩小的整屏画面是不是花的：整列被拖成竖条，一片死灰，或者一大片纯绿"""
    h, w = thumb.shape[:2]
    c = thumb[int(h * .14):int(h * .86), int(w * .03):int(w * .97)].astype(np.float32)
    if ((c[..., 1] > 110) & (c[..., 0] < 60) & (c[..., 2] < 60)).mean() > .15:
        return True
    g = c.mean(-1)
    if g.std() < 3:
        return bool(110 < g.mean() < 146)
    down, across = np.abs(np.diff(g, axis=0)).mean(), np.abs(np.diff(g, axis=1)).mean()
    return bool(down < .45 * (across + .3))
