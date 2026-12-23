# -*- coding: utf-8 -*-
"""一个录像从头到尾怎么处理：扫描、认击杀 -> 挑高光 -> 剪 -> 检查成品。"""
import os
import re
from collections import namedtuple

from . import cutter, pick, reader, scan, twins
from .rounds import count, hint

# 一个录像的处理结果，对应 report.csv 里的一行
Result = namedtuple("Result", "state kills seconds gb note", defaults=(0, 0.0, 0.0, ""))

# 去哪儿、怎么剪。out 放成品，check 放截图和清单，store 放识别结果，work 放临时文件
Job = namedtuple("Job", "out check store work conf")

# 剪之前先看一遍的结果：did 是击杀怎么认出来的；kinds 是有哪些高光，seconds 和 gb 是大概多长多大；
# why 是没什么可剪的原因，有它就不用剪
Look = namedtuple("Look", "did kinds seconds gb why", defaults=("", 0.0, 0.0, ""))


def lost(clip, path, segs):
    """成品里断开超过 0.1 秒、原片那里却有东西的地方：[(画面还是声音, 成品第几秒, 断开几秒)]。
    原片自己就卡了一下的不算。"""
    out, total = [], sum(b - a for a, b in segs)
    for which, name in (("v:0", "画面"), ("a:0", "声音")):
        t = sorted(p for _, _, p, _ in reader.packets(clip, [], which=which))
        gaps = [(x, y) for x, y in zip([0.0] + t, t + [total]) if y - x > .1]
        off, there = 0.0, []                                 # there: 原片里有的，换算成在成品里的时间
        for a, b in segs if gaps else ():
            there += [off + p - a for _, _, p, _ in reader.packets(
                path, ["-ss", "%.3f" % max(a - 1, 0), "-t", "%.3f" % (b - a + 2)], which=which) if a <= p < b]
            off += b - a
        out += [(name, x, y - x) for x, y in gaps if any(x + .03 < p < y - .03 for p in there)]
    return out


def check(clip, path, info, segs):
    """成品从头到尾再读一遍：长度、尺寸对不对，有没有花屏，接口和结尾有没有少一截"""
    got, seconds = reader.probe(clip), sum(b - a for a, b in segs)
    if abs(got["dur"] - seconds) > 2.5 or (got["w"], got["h"]) != (info["w"], info["h"]):
        raise RuntimeError("成品检查没通过（应为 %.0f 秒，实际 %.0f 秒）" % (seconds, got["dur"]))
    bad = []
    res = reader.read(clip, got, reader.CHECK, lambda t, img: bad.append(reader.broken(img)), seconds=120)
    unread = res.start + sum(b - a for a, b in res.holes)
    if not bad or sum(bad) > .1 * len(bad) or unread > max(2.0, .1 * seconds):
        raise RuntimeError("成品检查没通过（%d 张图里有 %d 张花屏，%.1f 秒读不出来）" % (
            len(bad), sum(bad), unread))
    gone = lost(clip, path, segs)
    if gone:
        raise RuntimeError("成品检查没通过（%s在第 %.1f 秒少了 %.2f 秒）" % gone[0])


def plan(r, named, conf):
    """r 是识别结果。返回 (要剪的几处, 要留下的几段, 关键帧, 解码时间)"""
    timing, keys, dts = dict(cutter.TIMING, **conf["timing"]), r["keys"], r["dts"]
    if len(keys) > 3 and dts[0] < 0:            # 开头那一帧解码时间为负，拼接时会错位，跳过
        keys, dts = keys[1:], dts[1:]
    damaged = [tuple(x) for x in r["damaged"]] + ([(-1e9, r["start"])] if r["start"] > .5 else [])
    found = pick.scenes(r["name"], named, [scan.unpack(k) for k in r["kills"]], r["changes"], conf, r["won"], damaged)
    segs = cutter.segments([([k.time for k in s.kills], s.short, pick.whole(
        s, r["held"], timing, r["changes"], r["deaths"], r["won"] or ())) for s in found],
        keys, r["info"]["end"], r["changes"], damaged, timing, r["deaths"], r["won"] or ())
    return found, segs, keys, dts


def finished(name, out):
    """这个录像已经剪好的成品，没有就返回 None"""
    kind = r"(highlight|\d+k|1v\d|flick|1tap|snipe|transfer|collateral)"
    for f in os.listdir(out):
        if f.startswith(name) and re.fullmatch(r" - %s( \+ %s)*\.mp4" % (kind, kind), f[len(name):]):
            return f
    return None


def unread(r):
    """有多少没读到，写在说明后面"""
    lost = sum(b - a for a, b in r["holes"] + r["damaged"]) + r["start"]
    return "；原片有 %.0f 秒是坏的或没读到" % lost if lost >= 1 else ""


def why_not(r, found):
    """为什么没剪"""
    if not r["kills"]:
        return "没认出你自己的击杀（回放里的提示没有黄边，认不出来）" + unread(r)
    if all(k["early"] for k in r["kills"]):
        return "录像一开始就有击杀提示，击杀本身没录到" + unread(r)
    if not found:
        return "有 %d 次击杀，没有算得上高光的" % len(r["kills"]) + unread(r)
    return "击杀都在原片坏掉的那一段里" + unread(r)


def look(path, named, job, keep=False):
    """认出击杀，算好要剪哪几段，先不剪。返回 Look"""
    try:
        r, did = scan.load(path, job.store, job.work, keep)
    except scan.TooLong as e:
        return Look("跳过", why=str(e))
    found, segs, _, _ = plan(r, named, job.conf)
    seconds = sum(b - a for a, b in segs)
    return Look(did, pick.label(found), seconds, os.path.getsize(path) / 1e9 * seconds / r["info"]["dur"],
                "" if segs else why_not(r, found))


def repeated(recordings, store, conf, failed=()):
    """同一段存了好几遍的，只剪一份。recordings: [(路径, 改过名没有, 以前剪好了没有)]；failed 是上次没剪成的名字，
    有别的就用别的。返回 {多余的那个的名字: 留下的那个的名字}"""
    clips = []
    for path, named, done in recordings:
        r = scan.stored(path, store, done)
        if not r:
            continue
        if r["recogniser"] == scan.RECOGNISER:
            found, segs, _, _ = plan(r, named, conf)
            times = [k.time for s in found for k in s.kills if any(a <= k.time <= b for a, b in segs)]
        else:                                                 # 以前剪好的，旧办法认的，不值得为它重新认：当每一杀都在
            times = [k["t"] for k in r["kills"]]
        if times:
            clips.append(twins.Clip(r, os.path.getmtime(path), named, done, r["name"] in failed, times))
    return twins.spare(clips)


def describe(clip, named, r, found, segs):
    """一个成品在清单里怎么写"""
    n, name, seconds = max(count(s.kills) for s in found), r["name"], sum(b - a for a, b in segs)
    want = hint(name) if named else None
    notes = [] if named else ["%s %d 处" % (kind, sum(s.kind == kind for s in found))
                              for kind in dict.fromkeys(s.kind for s in found)]
    notes += ["分成 %d 段拼接" % len(segs)] if len(segs) > 1 else []
    if want and n != want:
        notes.append("名字写 %d 杀，认出 %d 杀" % (want, n))
    notes.append("原片 " + " + ".join("%d:%02d-%d:%02d" % (
        a // 60, a % 60, b // 60, b % 60) for a, b in segs))
    return Result("剪好", n, seconds, os.path.getsize(clip) / 1e9, "；".join(notes) + unread(r))


def recall(path, named, job):
    """已经剪好、清单里却没有的（上次剪到一半关掉了，或者清单被别的软件占着）：不重剪，只补上那一行"""
    clip = os.path.join(job.out, finished(scan.stem(path), job.out))
    r, _ = scan.load(path, job.store, job.work)
    found, segs, _, _ = plan(r, named, job.conf)
    seconds = reader.probe(clip)["dur"]
    if segs and abs(sum(b - a for a, b in segs) - seconds) < 1:
        return describe(clip, named, r, found, segs)
    return Result("剪好", 0, seconds, os.path.getsize(clip) / 1e9, "按以前的设置剪的")


def do_one(path, named, job):
    """剪一个录像。返回 Result"""
    name = scan.stem(path)
    if finished(name, job.out):
        return Result("已有")
    r, _ = scan.load(path, job.store, job.work)
    found, segs, keys, dts = plan(r, named, job.conf)
    if not segs:
        return Result("没剪", note=why_not(r, found))
    dst = os.path.join(job.out, "%s - %s.mp4" % (name, "highlight" if named else pick.label(found)))
    cutter.cut(path, segs, dst, keys, dts, job.work, lambda clip: check(clip, path, r["info"], segs))
    cutter.contact_sheet(dst, segs, [k.time for s in found for k in s.kills], os.path.join(job.check, name + ".jpg"))
    return describe(dst, named, r, found, segs)
