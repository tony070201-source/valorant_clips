# -*- coding: utf-8 -*-
"""扫描：每个录像只读一遍，存一份约 10 MB 的小数据，之后改识别办法就不用再读原片。

每个录像一个 zip：
  info.json     录像信息、关键帧、每张小图的时间、哪里没读到、自己的每次击杀
  sheet.mp4     整段录像每零点几秒一张的小图（击杀提示、比分、子弹数、缩小的整屏）
  kill_NN.mp4   每次击杀前后约 2.4 秒，每秒 60 张（看有没有甩枪、开了几枪）
这些只留在自己电脑上：输出文件夹里会放一个 .gitignore，不会被提交到仓库。
原片只读，不会改动。能随时关掉，下次接着扫。
"""
import csv
import json
import os
import re
import shutil
import subprocess
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import files, reader
from .ffmpeg import IS_WIN, encoder, run
from .killfeed import find_rows, follow
from .rounds import round_changes

VERSION = 3
MAX_MINUTES = 12          # 比这更长的整场录像先跳过
BEFORE, AFTER = 1.9, .5   # 每次击杀前后各存几秒
WORKERS = min(8, max(3, (os.cpu_count() or 4) * 3 // 4))    # 同时扫几个，把显卡和 CPU 都用满
RESERVE_GB = 20           # 磁盘至少留这么多空间


def windows(kills, start, end):
    """把每次击杀前后的时间段连起来"""
    out = []
    for k in kills:
        a, b = max(k.before - BEFORE + .25, start), min(k.t + AFTER, end)
        if out and a <= out[-1][1] + .3:
            out[-1][1] = max(b, out[-1][1])
        elif b - a > .3:
            out.append([a, b])
    return out


def save_window(path, info, a, b, dst):
    """把 a..b 这一小段缩小后存下来，每秒 60 张"""
    first = "trim=end=%.3f,fps=60:start_time=%.4f," % (b, a)
    vf = reader.graph(info, reader.KILL, first, "format=yuv444p")
    err = ""
    for way in reader.ways(info, True):
        try:
            _, _, err = run(["-nostats", "-y", "-copyts"] + way +
                            ["-noaccurate_seek", "-seek_timestamp", "1", "-ss", "%.4f" % (a + .001),
                             "-t", "%.3f" % (b - a + 15), "-i", path, "-filter_complex", vf,
                             "-map", "[o]", "-fps_mode", "passthrough", "-c:v", "libx264",
                             "-preset", "veryfast", "-crf", "23", "-f", "mp4", dst], timeout=120)
        except subprocess.TimeoutExpired:
            err = "卡住"
            continue
        t = [float(x) for x in re.findall(r"pts_time:\s*(-?[\d.]+)", err)]
        if len(t) >= .7 * 60 * (b - a) and os.path.exists(dst):
            return dict(a=round(t[0], 4), b=round(t[-1], 4), n=len(t), how=" ".join(way))
    return dict(a=round(a, 4), b=round(b, 4), n=0, how="失败", log=err.strip()[-300:])


def scan_one(path, work):
    """扫一个录像，结果写进 work 文件夹。返回要存成 info.json 的内容"""
    t0 = time.monotonic()
    st = os.stat(path)
    info = reader.probe(path)
    out = dict(version=VERSION, name=os.path.splitext(os.path.basename(path))[0], size=st.st_size,
               mtime=int(st.st_mtime), info=info)
    if info["dur"] > MAX_MINUTES * 60:
        out["skip"] = "录像有 %d 分钟，太长，先跳过" % (info["dur"] / 60)
        return out
    size = reader.SCAN[:2]
    enc = encoder(size, os.path.join(work, "sheet.mp4"), 23)
    times, rows, score, bad = [], [], [], []

    def sink(t, img):
        enc.stdin.write(img.tobytes())
        times.append(t)
        rows.append(find_rows(reader.part(img, reader.SCAN, "feed")))
        score.append(reader.part(img, reader.SCAN, "score").copy())
        bad.append(reader.broken(reader.part(img, reader.SCAN, "full")))
    try:
        res = reader.read(path, info, reader.SCAN, sink)
    finally:
        enc.stdin.close()
        enc.wait()
    t1 = time.monotonic()
    order = np.argsort(times)
    ts = [times[i] for i in order]
    seen = [[] if bad[i] else rows[i] for i in order]
    kills = follow(ts, seen)
    changes = round_changes(np.array(ts), np.array([score[i] for i in order])) if len(ts) > 9 else []
    clips = []
    for i, (a, b) in enumerate(windows(kills, res.start, info["end"])):
        name = "kill_%02d.mp4" % i
        clips.append(dict(file=name, **save_window(path, info, a, b, os.path.join(work, name))))
    out.update(start=round(res.start, 3), times=[round(t, 4) for t in times],
               broken=[i for i, x in enumerate(bad) if x], holes=res.holes, damaged=res.damaged,
               steps=res.steps,
               keys=[round(float(x), 5) for x in res.keys], dts=[round(float(x), 5) for x in res.dts],
               kills=[dict(t=round(k.t, 3), before=round(k.before, 3), last=round(k.last, 3),
                           number=k.number, ult=k.ult, early=k.early) for k in kills],
               changes=[round(c, 2) for c in changes], clips=clips,
               sec=[round(t1 - t0, 1), round(time.monotonic() - t1, 1)])
    return out


def first_ones(base):
    """上次没剪成的先扫，好早点知道修好了没有"""
    try:
        with open(os.path.join(base, "Highlights", "_check", "report.csv"), encoding="utf-8-sig") as f:
            return {r[0] for r in csv.reader(f) if len(r) > 1 and r[1] in ("出错", "没剪")}
    except OSError:
        return set()


def main(base, dst=None):
    dst = os.path.abspath(dst or os.path.join(files.ROOT, "_scan"))
    named, unnamed, friends = files.collect(base, files.settings()["skip_words"])
    todo = named + unnamed
    if not todo:
        print("在 %s 里没找到 Valorant 录像。" % base)
        return
    work = os.path.join(dst, "work")
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(dst, ".gitignore"), "w") as f:
        f.write("*\n")
    urgent = first_ones(base)

    def stem(p):
        return os.path.splitext(os.path.basename(p))[0]
    todo.sort(key=lambda p: stem(p) not in urgent)
    left = [p for p in todo if not os.path.exists(os.path.join(dst, stem(p) + ".zip"))]
    print("扫描 Valorant 录像（只读，不会改动原片）\n")
    print("  改过名的 %d 个，没改过名的 %d 个，朋友的 %d 个不扫。" % (len(named), len(unnamed), len(friends)))
    print("  已经扫过 %d 个，这次扫 %d 个。" % (len(todo) - len(left), len(left)))
    print("  结果存在 %s\n" % dst)
    print("窗口最小化就行。想停就直接关掉，下次双击会接着扫。\n", flush=True)
    if IS_WIN:
        try:                                               # 跑的时候别让电脑睡眠，结束自动恢复
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        except Exception:
            pass
    lock, t0, count, stop = threading.Lock(), time.monotonic(), [0, 0], threading.Event()

    def say(line):
        print(line, flush=True)
        with open(os.path.join(dst, "log.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%m-%d %H:%M:%S ") + line + "\n")

    def job(i_path):
        i, path = i_path
        if stop.is_set():
            return
        if shutil.disk_usage(dst).free < RESERVE_GB * 1e9:
            stop.set()
            say("磁盘剩余不到 %d GB，先停在这里。" % RESERVE_GB)
            return
        name, tmp = stem(path), os.path.join(work, "%04d" % i)
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp, exist_ok=True)
        try:
            r = scan_one(path, tmp)
            with open(os.path.join(tmp, "info.json"), "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False)
            pack = os.path.join(work, "%04d.zip" % i)
            with zipfile.ZipFile(pack, "w", zipfile.ZIP_STORED) as z:
                for n in sorted(os.listdir(tmp)):
                    z.write(os.path.join(tmp, n), n)
            files.move(pack, os.path.join(dst, name + ".zip"))
            if "skip" in r:
                note = r["skip"]
            else:
                lost = sum(b - a for a, b in r["holes"])
                note = "读到 %d 张图，自己击杀 %d 次，用时 %d 秒" % (len(r["times"]), len(r["kills"]), sum(r["sec"]))
                if r["start"] > 1:
                    note += "；开头 %.0f 秒是坏的" % r["start"]
                for a, b in r["damaged"]:
                    note += "；%d:%02d-%d:%02d 是坏的" % (a // 60, a % 60, b // 60, b % 60)
                if lost >= 1:
                    note += "；有 %.0f 秒没读到" % lost
        except Exception as e:
            note = "出错：" + str(e).replace("\n", " ")[:300]
            count[1] += 1
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        with lock:
            count[0] += 1
            n, rest = count[0], len(left) - count[0]
            eta = (time.monotonic() - t0) / n * rest / 60
            say("[%d/%d] %s  %s%s" % (n, len(left), name, note,
                                      "（还剩约 %d 分钟）" % (eta + 1) if n >= 4 and rest else ""))

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(job, enumerate(left)))
    shutil.rmtree(work, ignore_errors=True)
    say("扫描结束，用时 %d 分钟，出错 %d 个。" % ((time.monotonic() - t0) / 60 + 1, count[1]))
