# -*- coding: utf-8 -*-
"""扫描：每个录像只读一遍，把有用的画面缩小存下来，再从里面认击杀。

扫描一个录像得到：
  info.json     录像信息、关键帧、每张小图的时间、哪里没读到
  sheet.mp4     整段录像每零点几秒一张的小图（击杀提示、比分、子弹数、缩小的整屏）
  kill_NN.mp4   每次击杀前后约 2.4 秒，每秒 60 张（看有没有甩枪、开了几枪）
从这些小图里认出来的结果再存成一个很小的 json。以后想改秒数、改标准，直接用它重新剪，不用再读原片。
用 --scan 时连小图一起留着（每个录像约 10 MB），以后识别办法改进了也不用再读原片。
这些只留在自己电脑上，不会被提交到仓库。原片只读，不会改动。
"""
import json
import os
import re
import shutil
import subprocess
import time
import uuid
import zipfile
from collections import deque

import numpy as np

from . import ability, alive, clock, enemy, files, moves, places, reader, voice
from .ffmpeg import encoder, pictures, run
from .killfeed import Kill, deaths, find_fall, find_rows, follow, own_name
from .rounds import apart
from .score import both, digits, round_ends
from .shapes import draw

VERSION = 3               # 存的东西变了就加一
RECOGNISER = 15           # 识别办法变了就加一，旧结果会自动重做
MAX_MINUTES = 90          # 比这更长的不剪，多半不是一场比赛
BEFORE, AFTER = 1.9, .5   # 每次击杀前后各存几秒


class TooLong(RuntimeError):
    pass


# ---------------------------------------------------------------- 读原片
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


def watch(path, folder):
    """把一个录像读一遍，小图存进 folder"""
    t0, st = time.monotonic(), os.stat(path)
    info = reader.probe(path)
    if info["dur"] > MAX_MINUTES * 60:
        raise TooLong("录像有 %d 分钟，太长了，这个要单独处理" % (info["dur"] / 60))
    times, rows = [], []
    with encoder(reader.SCAN[:2], os.path.join(folder, "sheet.mp4"), 23) as add:
        def sink(t, img):
            add(img)
            times.append(t)
            bad = reader.broken(reader.part(img, reader.SCAN, "full"))
            rows.append([] if bad else find_rows(reader.part(img, reader.SCAN, "feed")))
        res = reader.read(path, info, reader.SCAN, sink)
    if not times:
        last = res.steps[-1]["log"][-1:] if res.steps else []
        raise RuntimeError("解码失败：%s" % (last[0] if last else "整段都没有完好的画面"))
    order = np.argsort(times)
    kills = follow([times[i] for i in order], [rows[i] for i in order])
    clips = []
    for i, (a, b) in enumerate(windows(kills, res.start, info["end"])):
        name = "kill_%02d.mp4" % i
        clips.append(dict(file=name, **save_window(path, info, a, b, os.path.join(folder, name))))
    meta = dict(version=VERSION, name=stem(path), size=st.st_size, mtime=int(st.st_mtime), info=info,
                start=round(res.start, 3), times=[round(t, 4) for t in times], holes=res.holes,
                damaged=res.damaged, steps=res.steps, keys=[round(float(x), 5) for x in res.keys],
                dts=[round(float(x), 5) for x in res.dts], clips=clips, sec=round(time.monotonic() - t0, 1))
    write_json(meta, os.path.join(folder, "info.json"))


# ---------------------------------------------------------------- 从小图里认
def trusted(meta):
    """能用的画面从几秒开始。

    版本 1、2 的扫描还不知道：开头坏掉的那段里偶尔夹着一小截解得出来的，其实是很久以后的画面。
    所以从第一截连着 5 秒以上都有关键帧的地方算起。版本 3 起读的时候就已经排除了。"""
    keys, start = np.array(meta["keys"]), meta["start"]
    if meta["version"] >= 3 or meta["info"]["codec"] != "h264" or len(keys) < 8 or \
            np.median(np.diff(keys)) > reader.MAX_GAP:
        return start
    i = 0
    while True:
        e = i
        while e + 1 < len(keys) and keys[e + 1] - keys[e] <= 1.0:
            e += 1
        if e + 1 == len(keys) or keys[e] - keys[i] >= reader.ISLAND or keys[e + 1] > 80:
            return start
        i = e + 1
        start = max(start, float(keys[i]))


def rounds(ts, score, timer, full):
    """每一回合什么时候分出输赢、其中哪些是自己赢的、画面到第几秒为止还是这一回合的，还有切出去看别的了的几段。
    没有回合的模式，第二个是 None，后面都是空的"""
    mine, theirs = both(score)
    ends, won = round_ends(ts, score, mine, theirs)
    if won is None:
        return ends, None, [], []
    left = clock.read(timer)
    over, away = clock.aftermath(ts, ends, left, *clock.changes(full), mine, theirs)
    return [c for c, _ in over], [c for end, (c, _) in zip(ends, over) if end in won], [u for _, u in over], away


def recognise(folder):
    """从扫描存下来的小图里，认出自己的每次击杀、是怎么打的、每一回合什么时候结束、谁赢的、自己什么时候死、
    大招什么时候在手上、什么时候在开枪、什么时候在放技能和换弹、自己的名字是什么样子"""
    with open(os.path.join(folder, "info.json"), encoding="utf-8") as f:
        meta = json.load(f)
    start, times, rows, falls, held, left, spare, bars, hand, score, timer, full = trusted(meta), meta["times"], *([] for _ in range(10))
    for img in pictures(os.path.join(folder, "sheet.mp4"), reader.SCAN[:2]):
        bad = reader.broken(reader.part(img, reader.SCAN, "full"))
        rows.append([] if bad else find_rows(reader.part(img, reader.SCAN, "feed")))
        falls.append(None if bad else find_fall(reader.part(img, reader.SCAN, "feed")))
        held.append("" if bad else ability.in_hand(reader.part(img, reader.SCAN, "ammo")))
        left.append(None if bad else moves.bullets(reader.part(img, reader.SCAN, "ammo")))
        spare.append(moves.spare(reader.part(img, reader.SCAN, "ammo")))
        bars.append([None] * 4 if bad else ability.charges(reader.part(img, reader.SCAN, "full")))
        hand.append("" if bad or left[-1] is not None else ability.hands(reader.part(img, reader.SCAN, "full")))
        score.append(digits(reader.part(img, reader.SCAN, "score")))
        timer.append(clock.strokes(reader.part(img, reader.SCAN, "score")))
        full.append(clock.tiny(reader.part(img, reader.SCAN, "full")))
    if len(rows) != len(times):
        raise RuntimeError("存下来的小图不完整：应该有 %d 张，读出来 %d 张" % (len(times), len(rows)))
    order = [i for i in np.argsort(times, kind="stable") if times[i] >= start - .01]
    ts = np.array([times[i] for i in order])
    kills = follow(ts, [rows[i] for i in order])
    changes, won, until, away = rounds(ts, *([x[i] for i in order] for x in (score, timer, full)))
    for c in meta["clips"]:
        mine = [k for k in kills if not k.early and c["n"] > 30 and c["a"] <= k.t <= c["b"] + .12]
        recent = deque(maxlen=int(60 * (BEFORE + AFTER)))    # 几杀连着时一段会很长，只留最近两秒多
        for i, img in enumerate(pictures(os.path.join(folder, c["file"]), reader.KILL[:2]) if mine else ()):
            recent.append((c["a"] + i / 60.0, img))
            while mine and recent[-1][0] > mine[0].t + .32:
                study(mine.pop(0), recent, meta["info"])
        for k in mine if recent else ():
            study(k, recent, meta["info"])
    left, spare, bars, hand = ([x[i] for i in order] for x in (left, spare, bars, hand))
    fired = moves.firing(ts, left, spare)
    fired += [[k.move.first, k.move.shot] for k in kills if k.move and k.move.fired]        # 打死人的那几枪，每秒 60 张里看得最准
    return dict(recogniser=RECOGNISER, name=meta["name"], size=meta["size"], info=meta["info"],
                start=round(start, 3), holes=meta["holes"], damaged=meta.get("damaged") or [],
                keys=meta["keys"], dts=meta["dts"], changes=[round(c, 2) for c in changes],
                won=None if won is None else [round(c, 2) for c in won], until=[round(u, 2) for u in until],
                away=[[round(a, 2), round(b, 2)] for a, b in away],
                deaths=[round(t, 2) for t in deaths(ts, [falls[i] for i in order])],
                held=ability.stretches(ts, [held[i] for i in order]),
                fired=[[round(float(a), 2), round(float(b), 2)] for a, b in sorted(fired)],
                cast=sorted(ability.casting(ts, bars, left, hand) + ability.occupied(ts, left, hand)),
                reloads=moves.reloads(ts, left, spare), me=draw(own_name(ts, [rows[i] for i in order], kills)),
                kills=[pack(k) for k in kills])


def study(k, recent, info):
    """看这一杀是怎么打的，当时是几打几。recent 是击杀前后的 (时间, 拼图)"""
    times, frames = zip(*recent)
    k.move = moves.study(times, frames, k)
    if k.move and k.gun in enemy.SNIPERS:
        k.foe = enemy.study(times, frames, k.move.shot)
    shot = k.move.shot if k.move else k.before              # 他一倒下头像就开始消失，所以看开枪之前的
    k.alive = alive.count([reader.part(f, reader.KILL, "full") for t, f in recent if shot - .4 < t < shot - .1], info)


def waits(path, r):
    """残局里隔得久的两杀，回去看原片：中间是不是一直守在同一个地方。r 是识别结果，记在后一杀上"""
    kills = [unpack(k) for k in r["kills"]]
    for a, b, saved in zip(kills, kills[1:], r["kills"][1:]):
        if b.alive and b.alive[0] == 1 and places.SHORT < b.time - a.time < places.LONG and not apart(a, b, r["changes"]):
            saved["stayed"] = round(places.stayed(path, r["info"], r["keys"], a.time, b.time), 2)


def pack(k):
    """击杀变成能存进 json 的样子"""
    out = {n: getattr(k, n) for n in k.__slots__ if n not in ("move", "foe")}
    out.update({n: round(float(out[n]), 3) for n in ("t", "before", "last")}, place=[float(x) for x in k.place])
    for n in ("move", "foe"):
        if getattr(k, n):
            out[n] = {a: v if v is None else round(float(v), 3) for a, v in getattr(k, n)._asdict().items()}
    return out


def unpack(d):
    d = dict(d)
    move, foe = d.pop("move", None), d.pop("foe", None)
    k = Kill(**d)
    k.move, k.foe = move and moves.Move(**move), foe and enemy.Foe(**foe)
    return k


# ---------------------------------------------------------------- 存和取
def stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def save(dst, write):
    """先写到旁边的临时文件里，写完整了再改名，中途关掉也不会留下半个。write(路径) 负责写"""
    write(dst + ".part")
    files.move(dst + ".part", dst)


def write_json(data, dst):
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def zip_up(folder, dst):
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_STORED) as z:
        for n in sorted(os.listdir(folder)):
            z.write(os.path.join(folder, n), n)


def missing(r, meta):
    """有没有哪次击杀，存下来的小图里没有它前后那两秒：扫描的时候还认不出它，识别办法改进以后才认出来"""
    return any(not k["early"] and not any(c["n"] > 30 and c["a"] <= k["t"] <= c["b"] + .12 for c in meta["clips"])
               for k in r["kills"])


def stored(path, store, old=False):
    """存好的识别结果。没有、或者是旧办法认的，返回 None。old：旧的也行。
    录像改了名，把这里的文件也改成一样的名字就还能用，所以叫什么看录像，不看里面写的"""
    try:
        with open(os.path.join(store, stem(path) + ".json"), encoding="utf-8") as f:
            r = json.load(f)
        return dict(r, name=stem(path)) if (old or r["recogniser"] == RECOGNISER) and r["size"] == os.path.getsize(path) else None
    except (OSError, ValueError, KeyError):
        return None


def load(path, store, work, keep=False):
    """一个录像的识别结果。存过就直接用；有扫描的小图就从里面认；都没有、或者小图不够用，才去读原片。
    keep：把小图也打包留在 store 里。返回 (结果, 这次做了什么)"""
    name, size = stem(path), os.path.getsize(path)
    saved, packed = os.path.join(store, name + ".json"), os.path.join(store, name + ".zip")
    have = os.path.exists(packed)
    r = stored(path, store) if have or not keep else None
    if r:
        return r, "用存好的结果"
    tmp = os.path.join(work, uuid.uuid4().hex)
    os.makedirs(tmp)
    try:
        r, did = None, "从扫描的小图里认"
        if have:
            with zipfile.ZipFile(packed) as z:
                z.extractall(tmp)
            with open(os.path.join(tmp, "info.json"), encoding="utf-8") as f:
                meta = json.load(f)
            if meta["size"] == size and "skip" not in meta:
                r = recognise(tmp)
                r = None if missing(r, meta) else r
        if r is None:
            did = "读了一遍原片"
            shutil.rmtree(tmp)
            os.makedirs(tmp)
            watch(path, tmp)
            if keep or have:                                 # 本来就留着小图的，换成新的
                save(packed, lambda dst: zip_up(tmp, dst))
            r = recognise(tmp)
        waits(path, r)
        r["name"] = name                                     # 存小图的时候录像可能叫别的名字
        r["loud"], r["talk"] = voice.listen(path)
        save(saved, lambda dst: write_json(r, dst))
        return r, did
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
