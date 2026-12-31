# -*- coding: utf-8 -*-
"""一个录像从头到尾怎么处理：扫描、认击杀 -> 挑高光 -> 剪 -> 检查成品。"""
import os
import re
from collections import namedtuple

from . import ability, cutter, fade, files, folders, pick, reader, scan, twins
from .rounds import comebacks, count, hints

# 一个录像的处理结果，对应 report.csv 里的一行。files 是剪出了几个
Result = namedtuple("Result", "state kills seconds gb note files", defaults=(0, 0.0, 0.0, "", 0))

# 去哪儿、怎么剪。out 放成品，check 放截图和清单，store 放识别结果，work 放临时文件
Job = namedtuple("Job", "out check store work conf")

# 剪之前先看一遍的结果：did 是击杀怎么认出来的；kinds 是有哪些高光，seconds 和 gb 是大概多长多大，
# files 是会剪出几个；why 是没什么可剪的原因，有它就不用剪
Look = namedtuple("Look", "did kinds seconds gb why files", defaults=("", 0.0, 0.0, "", 0))

# 一个成品：found 是里面的几处高光，segs 是要留下的几段
Clip = namedtuple("Clip", "found segs")


def lost(clip, path, segs):
    """成品里断开超过 0.1 秒、原片那里却有东西的地方：[(画面还是声音, 成品第几秒, 断开几秒)]。
    原片自己就卡了一下的不算。"""
    out, first = [], reader.begins(clip)
    end = first + sum(b - a for a, b in segs)
    for which, name in (("v:0", "画面"), ("a:0", "声音")):
        t = sorted(p for _, _, p, _ in reader.packets(clip, [], which=which))
        gaps = [(x, y) for x, y in zip([first] + t, t + [end]) if y - x > .1]
        off, there = first, []                               # there: 原片里有的，换算成在成品里的时间
        for a, b in segs if gaps else ():
            there += [off + p - a for _, _, p, _ in reader.packets(
                path, ["-ss", "%.3f" % max(a - 1, 0), "-t", "%.3f" % (b - a + 2)], which=which) if a <= p < b]
            off += b - a
        out += [(name, x - first, y - x) for x, y in gaps if any(x + .03 < p < y - .03 for p in there)]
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


def polish(clip, path, r, segs, down):
    """拼好、还没正式放过去的成品：还是很响的接口和结尾，声音用 down 秒弱下去（0 就不要渐弱），然后检查。返回有几处没能渐弱"""
    hard = [at for at in cutter.noisy(segs, r["loud"]) if down and not fade.soften(clip, at, down)]
    check(clip, path, r["info"], segs)
    return len(hard)


def plan(r, named, conf):
    """r 是识别结果。返回 ([Clip]，一个回合一个, 一个都没有的原因, 关键帧, 解码时间)"""
    timing, keys, dts = dict(cutter.TIMING, **conf["timing"]), r["keys"], r["dts"]
    if len(keys) > 3 and dts[0] < 0:            # 开头那一帧解码时间为负，拼接时会错位，跳过
        keys, dts = keys[1:], dts[1:]
    if r["away"]:                               # 切出去看别的了，和坏画面一样绕开，也不在里面下刀
        keys, dts = zip(*[(k, d) for k, d in zip(keys, dts) if not any(x < k < y for x, y in r["away"])] or [(), ()])
    damaged = [tuple(x) for x in r["damaged"] + r["away"]] + ([(-1e9, r["start"])] if r["start"] > .5 else [])
    kills = [scan.unpack(k) for k in r["kills"]]
    found = pick.scenes(r["name"], named, kills, r["changes"], conf, r["won"], damaged)
    rounds = dict(zip(r["changes"], r["until"]))                # 没有回合的模式是空的
    back = {} if r["won"] is None else comebacks([k.time for k in kills if k.gun], r["deaths"])  # 没有回合的，死了都会重生；死后技能打死的，人没活过来
    clips = [Clip(one, cutter.segments([([k.time for k in s.kills], s.short, pick.whole(
        s, r["held"], timing, rounds, r["deaths"], r["won"] or ())) for s in one],
        keys, r["info"]["end"], rounds, damaged, timing, r["deaths"], r["won"] or (), r["fired"], r["talk"],
        r["loud"], ability.busy(r["cast"], r["held"]), r["reloads"], back)) for one in found]
    clips = [c for c in clips if c.segs]
    return clips, "" if clips else why_not(r, found), keys, dts


def title(name, i, n):
    """一个录像剪出 n 个，第 i 个的名字。从名字就看得出来剪全了没有"""
    return "%s (%d of %d)" % (name, i, n) if n > 1 else name


def called(name, i, clips):
    """第 i 个成品的文件名，从 1 数起。名字里只有日期和时间、看不出是什么的，后面写上是哪种高光；剪出几个的也写，好分得清"""
    plain = len(clips) == 1 and not files.UNNAMED.search(name)
    return "%s - %s.mp4" % (title(name, i, len(clips)), "highlight" if plain else pick.label(clips[i - 1].found))


def made(out):
    """已经有的成品，不管在里面哪个文件夹里：{文件名: 从 out 算起的路径}。同名的算外面那个，Windows 上大小写不同也是同名"""
    have = {}
    for folder, inside, names in os.walk(out):
        if folder == out:                                                     # 成品直接放在一个盘里的，别去翻回收站
            inside[:] = [d for d in inside if d.lower() != "$recycle.bin"]
        for n in names:
            have.setdefault(os.path.normcase(n), os.path.relpath(os.path.join(folder, n), out))
    return have


def finished(name, out, there=None):
    """这个录像已经剪好的几个成品，按顺序排好，是从 out 算起的路径。一个都没有，或者有几个回合还没剪完，就是空的。
    there 是 made(out)，要问很多个录像时先列好"""
    kind, have, name = r"(?:\d+k|1v\d|flick|1tap|snipe|transfer|collateral)", {}, os.path.normcase(name)
    mine = re.compile(r"(?: - highlight|(?: \((\d+) of (\d+)\))? - %s(?: \+ %s)*)\.mp4" % (kind, kind))
    for f, path in (made(out) if there is None else there).items():
        m = f.startswith(name) and mine.fullmatch(f[len(name):])
        if m:
            have.setdefault(int(m[2] or 1), {})[int(m[1] or 1)] = path
    return next(([files[i] for i in sorted(files)] for n, files in have.items() if set(files) == set(range(1, n + 1))), [])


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
    clips, why, _, _ = plan(r, named, job.conf)
    seconds = sum(b - a for c in clips for a, b in c.segs)
    return Look(did, "，".join(pick.label(c.found) for c in clips), seconds,
                os.path.getsize(path) / 1e9 * seconds / r["info"]["dur"], why, len(clips))


def repeated(recordings, store, conf, failed=()):
    """同一段存了好几遍的，只剪一份。recordings: [(路径, 改过名没有, 以前剪好了没有)]；failed 是上次没剪成的名字，
    有别的就用别的。返回 {多余的那个的名字: 留下的那个的名字}"""
    clips = []
    for path, named, done in recordings:
        r = scan.stored(path, store, done)
        if not r:
            continue
        if r["recogniser"] == scan.RECOGNISER:
            times = [k.time for c in plan(r, named, conf)[0] for s in c.found for k in s.kills
                     if any(a <= k.time <= b for a, b in c.segs)]
        else:                                                 # 以前剪好的，旧办法认的，不值得为它重新认：当每一杀都在
            times = [k["t"] for k in r["kills"]]
        if times:
            clips.append(twins.Clip(r, os.path.getmtime(path), named, done, r["name"] in failed, times))
    return twins.spare(clips)


def describe(done, named, r, clips):
    """一个录像在清单里怎么写。done 是剪好的几个文件，clips 是它们里面有什么"""
    n, want = sorted((count(s.kills) for c in clips for s in c.found), reverse=True), hints(r["name"]) if named else []
    notes = ["名字写 %s 杀，认出 %s 杀" % tuple("、".join(map(str, x)) for x in (want, n))] if want and n != want else []
    notes += ["一个回合一个，剪成 %d 个" % len(clips)] if len(clips) > 1 else []
    for c in clips:
        notes += [] if named else ["%s %d 处" % (kind, sum(s.kind == kind for s in c.found))
                                   for kind in dict.fromkeys(s.kind for s in c.found)]
        notes += ["分成 %d 段拼接" % len(c.segs)] if len(c.segs) > 1 else []
        notes.append("原片 " + " + ".join("%d:%02d-%d:%02d" % (
            a // 60, a % 60, b // 60, b % 60) for a, b in c.segs))
    return Result("剪好", n[0], sum(b - a for c in clips for a, b in c.segs), sum(map(os.path.getsize, done)) / 1e9,
                  "；".join(notes) + unread(r), len(clips))


def recall(path, named, job):
    """已经剪好、清单里却没有的（上次剪到一半关掉了，或者清单被别的软件占着）：不重剪，只补上那一行"""
    done = [os.path.join(job.out, f) for f in finished(scan.stem(path), job.out)]
    r, _ = scan.load(path, job.store, job.work)
    clips, long = plan(r, named, job.conf)[0], [reader.probe(p)["dur"] for p in done]
    if len(clips) == len(done) and all(abs(sum(b - a for a, b in c.segs) - t) < 1 for c, t in zip(clips, long)):
        return describe(done, named, r, clips)
    return Result("剪好", 0, sum(long), sum(map(os.path.getsize, done)) / 1e9, "按以前的设置剪的", len(done))


def tidy(path, named, job):
    """以前剪好、还直接放在成品文件夹里的，分进文件夹。已经在哪个文件夹里的不动，可能是自己放的。
    返回 (分了几个, 现在移不动的有几个, 留在外面的有几个)"""
    name, r = scan.stem(path), scan.stored(path, job.store)
    have, clips, names, n = finished(name, job.out), plan(r, named, job.conf)[0] if r else [], folders.known(job.store), [0, 0, 0]
    want = {os.path.normcase(called(name, i, clips)): c.found for i, c in enumerate(clips, 1)}
    for f in have:
        if os.path.dirname(f):
            continue
        found = want.get(os.path.normcase(f))                  # 现在不会剪成这个名字的：是按以前的设置剪的，不知道里面有几杀
        to = os.path.join(job.out, folders.place(r, named, found, len(clips) == 1, names, job.conf), f) if found else ""
        if not found or os.path.exists(to):                    # 那里已经有一个的也不动，不能盖掉
            n[2] += 1
            continue
        try:
            files.move(os.path.join(job.out, f), to, 1)
            n[0] += 1
        except OSError:
            n[1] += 1
    return n


def do_one(path, named, job):
    """剪一个录像，一个回合存成一个文件。返回 Result"""
    name = scan.stem(path)
    if finished(name, job.out):
        return Result("已有")
    r, _ = scan.load(path, job.store, job.work)
    clips, why, keys, dts = plan(r, named, job.conf)
    if why:
        return Result("没剪", note=why)
    done, wrong, note, hard, down = [], [], "", [], dict(cutter.TIMING, **job.conf["timing"])["fade"]
    there, names = made(job.out), folders.known(job.store)
    for i, (found, segs) in enumerate(clips, 1):
        one, file = title(name, i, len(clips)), called(name, i, clips)
        old = there.get(os.path.normcase(file))                # 上次剪完这一个就关掉了
        dst = os.path.join(job.out, old or os.path.join(folders.place(r, named, found, len(clips) == 1, names, job.conf), file))
        done.append(dst)
        if old:
            continue
        try:                                                  # 一个没剪成，别的回合还是要剪
            cutter.cut(path, segs, dst, keys, dts, job.work, lambda clip: hard.append(polish(clip, path, r, segs, down)))
            kills = [k.time for s in found for k in s.kills]
            if not cutter.contact_sheet(dst, segs, kills, os.path.join(job.check, one + ".jpg")):
                note = "；截图没做出来"
        except Exception as e:
            wrong.append(e)
    if wrong:
        raise wrong[0]
    row = describe(done, named, r, clips)
    return row._replace(note=row.note + note + ("；声音没能渐弱" if any(hard) else ""))
