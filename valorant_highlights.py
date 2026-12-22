# -*- coding: utf-8 -*-
"""
Valorant 击杀高光自动剪辑（无损，不重新编码）

做法：只解关键帧 -> 认右上角击杀提示里带黄边的“自己的击杀” -> 按回合分组
     -> 挑出最精彩的那一回合 -> 去掉中间没动静的部分 -> 原画质拼成一个视频
原片只读，不会改动或删除。
"""
import csv
import os
import re
import shutil
import subprocess
import sys
import time

IS_WIN = os.name == "nt"
HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                   "valorant-highlights", "lib")


def bootstrap():
    """第一次运行时，把 ffmpeg（和 numpy，如果没有）装到单独的文件夹，不影响别的软件"""
    if os.path.isdir(LIB):
        sys.path.append(LIB)
    need = []
    try:
        import numpy  # noqa: F401
    except Exception:
        need.append("numpy")
    try:
        import imageio_ffmpeg  # noqa: F401
    except Exception:
        need.append("imageio-ffmpeg")
    if need:
        print("第一次运行，正在下载需要的组件：%s（约 40-60 MB）……" % "、".join(need), flush=True)
        os.makedirs(LIB, exist_ok=True)
        rc = subprocess.call([sys.executable, "-m", "pip", "install", "--quiet",
                              "--disable-pip-version-check", "--only-binary=:all:", "--upgrade",
                              "--target", LIB] + need)
        if rc:
            print("\n下载失败。请检查网络后重新双击运行。")
            sys.exit(1)
        if LIB not in sys.path:
            sys.path.append(LIB)
        import importlib
        importlib.invalidate_caches()


bootstrap()
import numpy as np  # noqa: E402

# ---------------------------------------------------------------- 可以调的参数
PRE = 4.0            # 每次击杀前留几秒
POST = 2.5           # 每次击杀后留几秒
TAIL = 6.0           # 最后一杀后面多留几秒（ACE / CLUTCH 字样）
JOIN = 7.0           # 两段之间空档短于这个秒数就不剪开
MIN_KILLS_UNNAMED = 3        # 没改过名的录像，至少几杀才剪
MAX_MINUTES = 12     # 比这更长的整场录像先跳过
RESERVE_GB = 60      # D 盘至少留这么多空间，低于就停
SKIP_WORDS = ("teammate", "friend")   # 队友 / 朋友的

KW, KH, SH = 360, 280, 44     # 识别用的小图尺寸
ROW0, ROW_PITCH, ROW_H, ROWS = 4, 39, 34, 7

FF = None
FLAGS = 0x00004000 | 0x08000000 if IS_WIN else 0   # 低优先级 + 不弹黑窗


def ff(args, binary=False, timeout=1800):
    p = subprocess.run([FF, "-hide_banner", "-nostdin"] + args, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, creationflags=FLAGS, timeout=timeout)
    err = p.stderr.decode("utf-8", "replace")
    return p.returncode, (p.stdout if binary else p.stdout.decode("utf-8", "replace")), err


# ---------------------------------------------------------------- 读视频
def probe(path):
    _, _, err = ff(["-i", path])
    m = re.search(r"Video:.*?(\d{3,5})x(\d{3,5})", err)
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if not (m and d):
        raise RuntimeError("读不出视频信息: " + err.strip()[-120:])
    fps = re.search(r"([\d.]+) fps", err)
    # 有 B 帧时，ffmpeg 的“只读关键帧”会把时间算错一两帧，这种文件改用完整读取
    rows, k = packets(path, ["-t", "1.5"])
    off = [(p - q) * k for q, p in rows]
    return dict(w=int(m.group(1)), h=int(m.group(2)),
                dur=int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3)),
                fps=float(fps.group(1)) if fps else 0.0,
                fast=["-discard:v", "nokey"] if off and max(off) - min(off) < .002 else [])


def packets(path, opt):
    """[(解码时间, 显示时间)], 时间单位"""
    _, out, _ = ff(["-copyts"] + opt + ["-i", path, "-map", "0:v:0", "-c", "copy", "-f", "framecrc", "-"])
    tb = re.search(r"#tb 0: (\d+)/(\d+)", out)
    rows = [x.split(",") for x in out.splitlines() if x and x[0] != "#"]
    return [(int(r[1]), int(r[2])) for r in rows], int(tb.group(1)) / int(tb.group(2)) if tb else 1.0


def key_table(path, info, seen):
    """关键帧的精确 (显示时间, 解码时间)。只保留解码器确认过的，拼接时用。"""
    rows, k = packets(path, info["fast"])
    t = np.array(sorted((p * k, q * k) for q, p in rows))
    near = np.searchsorted(seen, t[:, 0])
    gap = np.minimum(np.abs(t[:, 0] - seen[np.clip(near, 0, len(seen) - 1)]),
                     np.abs(t[:, 0] - seen[np.clip(near - 1, 0, len(seen) - 1)]))
    t = t[gap < .002]
    return t[:, 0], t[:, 1]


def frames(path, info, mode, lo=None, hi=None):
    """mode='key' 只解关键帧（快）；mode=数字 每秒解几帧。返回 (时间, 击杀栏小图, 比分小图)"""
    w, u = info["w"], info["h"] / 1080.0

    def crop(cw, ch, x, y):
        return "crop=%d:%d:%d:%d" % (round(cw * u) // 2 * 2, round(ch * u) // 2 * 2,
                                     max(0, round(x)) // 2 * 2, round(y * u) // 2 * 2)
    sc = "flags=area:in_color_matrix=bt709"
    vf = ("[0:v:0]%ssplit=2[a][b];[a]%s,scale=%d:%d:%s[k];[b]%s,scale=%d:%d:%s[s];"
          "[k][s]vstack,showinfo=checksum=0,format=rgb24[o]" % (
              "" if mode == "key" else "fps=%s," % mode,
              crop(720, 280, w - 740 * u, 92), KW, KH, sc,
              crop(360, 44, w / 2 - 180 * u, 28), KW, SH, sc))
    span = ["-ss", "%.3f" % lo, "-to", "%.3f" % hi] if lo is not None else []
    if mode == "key":
        ways = [["-threads", "4"] + info["fast"] + ["-skip_frame", "nokey"]]
    else:                                                  # 先用显卡解码，不行再用 CPU
        ways = [["-hwaccel", "auto"], ["-threads", "4"]]
    for way in ways:
        _, raw, err = ff(["-copyts"] + way + span + ["-i", path, "-filter_complex", vf, "-map", "[o]",
                                                     "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                         binary=True)
        if len(raw) >= KW * (KH + SH) * 3:
            break
    n = KW * (KH + SH) * 3
    fr = np.frombuffer(raw, np.uint8)[:len(raw) // n * n].reshape(-1, KH + SH, KW, 3)
    ts = np.array([float(x) for x in re.findall(r"pts_time:\s*(-?[\d.]+)", err)])
    c = min(len(fr), len(ts))
    if c == 0 and lo is None:
        raise RuntimeError("解码失败: " + err.strip()[-200:])
    return ts[:c], fr[:c, :KH], fr[:c, KH:]


# ---------------------------------------------------------------- 认自己的击杀
def masks(img):
    a = img.astype(np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx, mn = a.max(-1), a.min(-1)
    d = np.maximum(mx - mn, 1e-3)
    s = d / np.maximum(mx, 1)
    hue = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    yellow = (hue > 47) & (hue < 73) & (s > .33) & (mx > 150)
    teal = (hue > 150) & (hue < 186) & (s > .27) & (mx > 85)
    red = ((hue < 14) | (hue > 350)) & (s > .45) & (mx > 160)
    return yellow, teal, red


def row_stats(img, y, t, r, k):
    """第 k 行击杀提示的几个特征"""
    a = ROW0 + ROW_PITCH * k
    band = slice(a + 4, a + ROW_H - 4)
    rc, tc, yc = r[band].mean(0), t[band].mean(0), y[band].mean(0)
    red = rc[-60:].mean()
    win = np.convolve(yc, np.ones(26), "valid") / 26       # 头像框约 28 像素宽
    win[KW - 26 - 80:] = 0
    x = int(win.argmax())
    p = img[a:a + ROW_H].astype(np.float32)
    yl = np.minimum(p[..., 0], p[..., 1]) - p[..., 2]      # “偏黄”程度
    edge = (yl[0:2].mean(0) + yl[32:34].mean(0)) / 2       # 上下两条黄边
    inner = (yl[4:7].mean(0) + yl[27:30].mean(0)) / 2
    line = ((edge - inner)[x + 30:KW - 4] > 12).mean()
    # 红色部分左边紧挨着的应该是队友的青绿色
    cum = np.convolve(rc, np.ones(10), "valid") / 10
    xs = np.where(cum[x + 30:] > .5)[0]
    xr = x + 30 + int(xs[0]) if len(xs) else KW - 40
    teal = tc[max(xr - 26, 0):xr].mean()
    return red, tc[-24:].mean() - rc[-24:].mean(), float(win[x]), x, float(line), float(teal)


def own_rows(img):
    """一帧里，哪几行是自己的击杀。返回 [(行号, 特征, 位置)]"""
    y, t, r = masks(img)
    out = []
    for k in range(ROWS):
        red, tr, yel, x, line, teal = row_stats(img, y, t, r, k)
        if red >= .16 and tr < .1 and yel >= .07 and line >= .28 and teal >= .35:
            a = ROW0 + ROW_PITCH * k
            p = img[a + 5:a + 29, -108:].astype(np.float32).mean(-1)
            p = p.reshape(12, 2, 36, 3).mean((1, 3)).ravel()
            out.append((k, (p - p.mean()) / (p.std() + 1e-3), x))
    return out


def find_kills(ts, kf):
    """按时间跟踪击杀提示，同一条只算一次。返回 [(上一帧时间, 首次看到的时间, 特征)]"""
    seen, kills, prev_t = [], [], None        # seen: [行号, 特征, 最后看到的时间]
    for t, img in zip(ts, kf):
        t = float(t)
        rows, used = own_rows(img), set()
        for k, p, _ in rows:
            best, bi = 0, None
            for i, (sk, sp, st) in enumerate(seen):
                if i in used or sk < k or t - st > 8:
                    continue
                c = float((p * sp).mean())
                if c > best:
                    best, bi = c, i
            if best > .62:
                seen[bi] = [k, p, t]
            else:
                kills.append((t if prev_t is None else prev_t, t, p))
                seen.append([k, p, t])
                bi = len(seen) - 1
            used.add(bi)
        prev_t = t
    return kills


def refine(path, info, kills):
    """关键帧间隔大时，再细看一小段，把击杀时间定准"""
    out = []
    for lo, hi, p in kills:
        t = hi
        if hi - lo > 1.2:
            ts, kf, _ = frames(path, info, 5, lo, hi + .05)
            for a, img in zip(ts, kf):
                if any(float((p * q).mean()) > .62 for _, q, _ in own_rows(img)):
                    t = float(a)
                    break
        else:
            t = (lo + hi) / 2
        out.append(t)
    return sorted(out)


# ---------------------------------------------------------------- 分回合
def _blur(a, r):
    k = 2 * r + 1
    p = np.pad(a, ((0, 0), (r, r), (r, r)), mode="edge")
    c = np.cumsum(np.cumsum(np.pad(p, ((0, 0), (1, 0), (1, 0))), 1), 2)
    return (c[:, k:, k:] - c[:, :-k, k:] - c[:, k:, :-k] + c[:, :-k, :-k]) / (k * k)


def round_changes(ts, sc):
    """比分数字变化的时刻（= 一回合结束）"""
    n = len(ts)
    if n < 10:
        return []
    low = sc.min(-1).astype(np.float32)                  # 白色笔画在三个通道里都亮
    hp = np.clip(low - _blur(low, 7), 0, None)[:, 8:40]
    k = int(np.clip(round(3.0 / max(float(np.median(np.diff(ts))), .05)), 4, 14))
    sim = np.ones(n)
    for x0, x1 in ((26, 62), (300, 336)):                # 左边比分、右边比分
        q = hp[:, :, x0:x1].reshape(n, -1)
        q = q - q.mean(1, keepdims=True)
        q /= np.linalg.norm(q, axis=1, keepdims=True) + 1e-3
        for i in range(k, n - 3):
            a, b = np.median(q[i - k:i], 0), np.median(q[i:i + k], 0)
            sim[i] = min(sim[i], float((a * b).sum() /
                                       (np.linalg.norm(a) * np.linalg.norm(b) + 1e-6)))
    out, i = [], 0
    while i < n:
        if sim[i] < .78:
            j = i
            while j + 1 < n and sim[j + 1] < .78:
                j += 1
            out.append(float(ts[i + int(sim[i:j + 1].argmin())]))
            i = j
        i += 1
    return out


def split_rounds(kills, changes):
    """把击杀按回合分组。比分变了以后 9 秒内的击杀仍算上一回合。"""
    if not kills:
        return []
    groups = [[kills[0]]]
    for a, b in zip(kills, kills[1:]):
        if b - a > 100 or any(a - 3 < c and b > c + 9 for c in changes):
            groups.append([])
        groups[-1].append(b)
    return groups


def hint(name):
    """从名字里看这个片段应该有几杀：5k / ace / 1v4"""
    n = name.lower()
    m = re.findall(r"(\d)k\b", n)
    if m:
        return max(int(x) for x in m)
    if re.search(r"\bace\b", n):
        return 5
    m = re.findall(r"1v(\d)", n)
    return int(m[-1]) if m else None


def choose(groups, want, named=True):
    """名字写了几杀 -> 找够数的那一回合；没写几杀 -> 最后有击杀的那一回合；
    没改过名的录像 -> 击杀最多的那一回合。相同取更靠后的。"""
    if not groups:
        return []
    if named and not want:
        return groups[-1]
    best = None
    for g in groups:
        n = min(len(g), want) if want else len(g)
        if best is None or n >= best[0]:
            best = (n, g)
    return best[1]


# ---------------------------------------------------------------- 定剪切点
def segments(kills, info, changes=()):
    last = kills[-1]
    end = last + TAIL
    for c in changes:                                      # 赢下回合的画面也留住
        if last - 3 < c <= last + 15:
            end = max(end, c + 3.5)
    segs = []
    for k in kills:
        a, b = k - PRE, end if k == last else k + POST
        if segs and a - segs[-1][1] < JOIN:
            segs[-1][1] = max(b, segs[-1][1])
        else:
            segs.append([a, b])
    keys, out = info["keys"], []
    for a, b in segs:
        a = max(a, keys[0])
        a = float(keys[keys <= a + 1e-6][-1])               # 起点必须落在关键帧上
        b = min(b, info["dur"])
        nxt = keys[keys >= b]
        if len(nxt) and nxt[0] - b <= 2.2:                  # 终点也尽量落在关键帧上，接口更干净
            b = float(nxt[0])
        if out and a <= out[-1][1] + .3:
            out[-1][1] = max(b, out[-1][1])
        elif b - a > .8:
            out.append([a, b])
    return out


def cut(path, segs, dst, info):
    """原画质拼接：不解码、不重新编码。
    切点用解码时间算，并把每段的显示时间首尾对齐，接口处不重叠、不卡顿。"""
    keys, dts = info["keys"], info["dts"]

    def dec(t):
        i = int(np.abs(keys - t).argmin())
        return float(t - (keys[i] - dts[i]))
    tmp = dst + ".part.mp4"
    lst = dst + ".list.txt"
    q = os.path.abspath(path).replace("\\", "/").replace("'", "'\\''")
    ins = [max(dec(a), 0.0) for a, _ in segs]
    lead = [a - x for (a, _), x in zip(segs, ins)] + [None]
    with open(lst, "w", encoding="utf-8") as f:
        f.write("ffconcat version 1.0\n")
        for i, (a, b) in enumerate(segs):
            nxt = lead[i] if lead[i + 1] is None else lead[i + 1]
            f.write("file 'file:%s'\ninpoint %.6f\noutpoint %.6f\nduration %.6f\n" % (
                q, ins[i] + .001, dec(b) - .001, b - a + lead[i] - nxt))
    try:
        rc, _, err = ff(["-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
                         "-map", "0:v:0", "-map", "0:a?", "-c", "copy",
                         "-avoid_negative_ts", "make_zero", tmp], timeout=3600)
        if rc or not os.path.exists(tmp) or os.path.getsize(tmp) < 10000:
            raise RuntimeError("剪切失败: " + err.strip()[-300:])
        os.replace(tmp, dst)
    finally:
        for f in (lst, tmp):
            if os.path.exists(f):
                os.remove(f)


def sheet(dst, segs, kills, out_jpg):
    """每次击杀截一张小图拼成一排，方便检查"""
    pts, off = [0.3], 0.0
    for a, b in segs:
        pts += [off + (k - a) + .9 for k in kills if a <= k <= b]
        off += b - a
    pts = (pts + [max(off - .7, .1)])[:8]
    args, fc = [], ""
    for i, t in enumerate(pts):
        args += ["-ss", "%.2f" % min(t, max(off - .3, 0)), "-i", dst]
        fc += "[%d:v:0]scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:-1:-1[v%d];" % (i, i)
    while len(pts) < 2:
        pts.append(0)
    n = len(pts)
    fc += "".join("[v%d]" % i for i in range(n))
    fc += "xstack=inputs=%d:fill=black:layout=%s[o]" % (
        n, "|".join("%d_%d" % (480 * (i % 4), 270 * (i // 4)) for i in range(n)))
    ff(["-y", "-v", "error"] + args + ["-filter_complex", fc, "-map", "[o]", "-frames:v", "1",
                                       "-q:v", "5", out_jpg])


def analyse(path):
    info = probe(path)
    if info["dur"] > MAX_MINUTES * 60:
        raise RuntimeError("录像有 %d 分钟，太长了，这个要单独处理" % (info["dur"] / 60))
    ts, kf, sc = frames(path, info, "key")
    keys, dts = key_table(path, info, ts)               # 剪切起点只能落在这些真正的关键帧上
    if len(keys) > 3 and dts[0] < 0:                     # 开头那一帧解码时间为负，拼接时会错位，跳过
        keys, dts = keys[1:], dts[1:]
    info["keys"], info["dts"] = keys, dts
    gap = float(np.diff(ts).max()) if len(ts) > 1 else 99.0
    if gap > 3.0:
        ts, kf, sc = frames(path, info, 2)
    elif info["dur"] - ts[-1] > .4:                      # 最后一个关键帧之后的尾巴也看一下
        t2, k2, s2 = frames(path, info, 3, float(ts[-1]) + .05, info["dur"])
        if len(t2):
            ts, kf, sc = np.append(ts, t2), np.concatenate([kf, k2]), np.concatenate([sc, s2])
    kills = refine(path, info, find_kills(ts, kf))
    changes = round_changes(ts, sc)
    return info, kills, changes, split_rounds(kills, changes)


# ---------------------------------------------------------------- 主程序
UNNAMED = re.compile(r"\d{4}[.-]\d\d[.-]\d\d\s+(- )?\d\d[.-]\d\d[.-]\d\d")


def collect(base):
    named, unnamed, friends = [], [], []
    val = os.path.join(base, "Valorant")
    for folder in (val, base):
        if not os.path.isdir(folder):
            continue
        for n in os.listdir(folder):
            p = os.path.join(folder, n)
            low = n.lower()
            if not low.endswith(".mp4") or not os.path.isfile(p):
                continue
            if UNNAMED.search(n):
                if low.startswith("valorant"):
                    unnamed.append(p)
            elif folder == val:
                (friends if any(w in low for w in SKIP_WORDS) else named).append(p)
    key = os.path.basename
    return sorted(named, key=key, reverse=True), sorted(unnamed, key=key, reverse=True), sorted(friends, key=key)


def gb(n):
    return n / 1e9


def do_one(path, out, chk, named):
    stem = os.path.splitext(os.path.basename(path))[0]
    dst = os.path.join(out, stem + " - highlight.mp4")
    if os.path.exists(dst):
        return "已有", 0, 0.0, 0.0, ""
    info, kills, changes, groups = analyse(path)
    want = hint(stem) if named else None
    best = choose(groups, want, named)
    if not best:
        return "没剪", 0, 0.0, 0.0, "没认出你自己的击杀"
    if not named and len(best) < MIN_KILLS_UNNAMED:
        return "没剪", len(best), 0.0, 0.0, "一回合最多 %d 杀" % len(best)
    segs = segments(best, info, changes)
    cut(path, segs, dst, info)
    want_len = sum(b - a for a, b in segs)
    got = probe(dst)
    if abs(got["dur"] - want_len) > 2.5 or (got["w"], got["h"]) != (info["w"], info["h"]):
        os.remove(dst)
        raise RuntimeError("成品检查没通过（应为 %.0f 秒，实际 %.0f 秒）" % (want_len, got["dur"]))
    sheet(dst, segs, best, os.path.join(chk, stem + ".jpg"))
    note = "分成 %d 段拼接" % len(segs) if len(segs) > 1 else ""
    if want and len(best) < want:
        note = (note + "；" if note else "") + "名字写 %d 杀，只认出 %d 杀" % (want, len(best))
    note += ("；" if note else "") + "原片 " + " + ".join("%d:%02d-%d:%02d" % (
        a // 60, a % 60, b // 60, b % 60) for a, b in segs)
    return "剪好", len(best), got["dur"], gb(os.path.getsize(dst)), note


def main():
    global FF
    import imageio_ffmpeg
    FF = imageio_ffmpeg.get_ffmpeg_exe()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = os.path.abspath(args[0]) if args else os.path.dirname(HERE)
    out = os.path.join(base, "Highlights")
    chk = os.path.join(out, "_check")
    named, unnamed, friends = collect(base)
    if not named and not unnamed:
        print("在 %s 里没找到 Valorant 录像。" % base)
        return
    os.makedirs(chk, exist_ok=True)
    size = [gb(sum(os.path.getsize(p) for p in g)) for g in (named, unnamed)]
    free = gb(shutil.disk_usage(out).free)
    print("Valorant 击杀高光自动剪辑（原画质，原片不会改动）\n")
    print("  1 = 只剪改过名的 %d 个，成品大约 %d GB" % (len(named), size[0] * .17 + 1))
    print("  2 = 全部都剪：再加没改过名的 %d 个，成品大约 %d GB" % (len(unnamed), sum(size) * .17 + 1))
    print("\n  磁盘还剩 %d GB。少于 %d GB 时会自动停。" % (free, RESERVE_GB))
    pick = "1"
    if "--all" in sys.argv:
        pick = "2"
    elif "--named" not in sys.argv:
        pick = input("\n输入 1 或 2 再按回车（直接回车 = 1）：").strip() or "1"
    todo = [(p, True) for p in named] + ([(p, False) for p in unnamed] if pick == "2" else [])
    if IS_WIN:
        try:                                               # 跑的时候别让电脑睡眠，结束自动恢复
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        except Exception:
            pass
    print("\n开始，共 %d 个。窗口最小化就行；想停就直接关掉，下次双击会接着剪。\n" % len(todo))
    t0, cnt, total, rows = time.time(), {}, 0.0, []
    report = os.path.join(chk, "report.csv")
    for i, (p, is_named) in enumerate(todo, 1):
        name = os.path.splitext(os.path.basename(p))[0]
        if gb(shutil.disk_usage(out).free) < RESERVE_GB:
            print("\n磁盘剩余不到 %d GB，先停在这里。" % RESERVE_GB)
            break
        try:
            r = do_one(p, out, chk, is_named)
        except KeyboardInterrupt:
            print("\n已停止。")
            break
        except Exception as e:
            r = ("出错", 0, 0.0, 0.0, str(e).replace("\n", " ")[:200])
        cnt[r[0]] = cnt.get(r[0], 0) + 1
        total += r[3]
        rows.append([name] + [r[0], r[1], "%.0f" % r[2], "%.2f" % r[3], r[4]])
        print("[%d/%d] %s  %s" % (i, len(todo), name, r[0]) +
              ("  %d 杀 %.0f 秒 %.1f GB" % r[1:4] if r[0] == "剪好" else "  " + r[4]), flush=True)
        done = i - cnt.get("已有", 0)
        if done and done % 10 == 0 and i < len(todo):
            print("        —— 还剩 %d 个，大约 %d 分钟" % (
                len(todo) - i, (time.time() - t0) / done * (len(todo) - i) / 60 + 1), flush=True)
        if r[0] != "已有":
            try:
                new = not os.path.exists(report)
                with open(report, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
                    w = csv.writer(f)
                    if new:
                        w.writerow(["片段", "结果", "击杀", "秒", "GB", "说明"])
                    w.writerow(rows[-1])
            except OSError:
                pass
    print("\n完成，用时 %d 分钟。" % ((time.time() - t0) / 60 + 1) +
          "，".join("%s %d 个" % kv for kv in cnt.items()) + "，新成品共 %.1f GB。" % total)
    if friends:
        print("队友 / 朋友的 %d 个没剪。" % len(friends))
    print("成品在 %s，截图和清单在 _check 文件夹。" % out)


if __name__ == "__main__":
    main()
