# -*- coding: utf-8 -*-
"""一个录像从头到尾怎么处理：读 -> 认击杀 -> 挑回合 -> 剪 -> 检查成品。"""
import os

import numpy as np

from . import cutter, files, reader
from .killfeed import find_rows, follow
from .rounds import choose, count, hint, round_changes, split_rounds

MIN_KILLS_UNNAMED = 3     # 没改过名的录像，至少几杀才剪
MAX_MINUTES = 12          # 比这更长的整场录像先跳过


class Result:
    """一个录像的处理结果，对应 report.csv 里的一行"""

    def __init__(self, state, kills=0, seconds=0.0, gb=0.0, note=""):
        self.state, self.kills, self.seconds, self.gb, self.note = state, kills, seconds, gb, note


def analyse(path):
    """读一遍录像，返回 (info, Reading, 自己的击杀, 比分变化时间)"""
    info = reader.probe(path)
    if info["dur"] > MAX_MINUTES * 60:
        raise RuntimeError("录像有 %d 分钟，太长了，这个要单独处理" % (info["dur"] / 60))
    times, rows, score = [], [], []

    def sink(t, img):
        bad = reader.broken(reader.part(img, reader.CUT, "full"))
        times.append(t)
        rows.append([] if bad else find_rows(reader.part(img, reader.CUT, "feed")))
        score.append(reader.part(img, reader.CUT, "score").copy())
    res = reader.read(path, info, reader.CUT, sink)
    if not times:
        last = res.steps[-1]["log"][-1:] if res.steps else []
        raise RuntimeError("解码失败：%s" % (last[0] if last else "整段都没有完好的画面"))
    order = np.argsort(times)
    ts = np.array(times)[order]
    kills = [k for k in follow(ts, [rows[i] for i in order]) if not k.early]   # 开头就在的，击杀本身没录到
    return info, res, kills, round_changes(ts, np.array([score[i] for i in order]))


def check(clip, info, seconds):
    """成品从头到尾再读一遍：长度、尺寸对不对，有没有花屏"""
    got = reader.probe(clip)
    if abs(got["dur"] - seconds) > 2.5 or (got["w"], got["h"]) != (info["w"], info["h"]):
        raise RuntimeError("成品检查没通过（应为 %.0f 秒，实际 %.0f 秒）" % (seconds, got["dur"]))
    bad = []
    res = reader.read(clip, got, reader.CUT, lambda t, img: bad.append(
        reader.broken(reader.part(img, reader.CUT, "full"))), seconds=120)
    lost = res.start + sum(b - a for a, b in res.holes)
    if not bad or sum(bad) > .1 * len(bad) or lost > max(2.0, .1 * seconds):
        raise RuntimeError("成品检查没通过（%d 张图里有 %d 张花屏，%.1f 秒读不出来）" % (
            len(bad), sum(bad), lost))


def do_one(path, out, chk, work, named):
    """处理一个录像"""
    stem = os.path.splitext(os.path.basename(path))[0]
    dst = os.path.join(out, stem + " - highlight.mp4")
    if os.path.exists(dst):
        return Result("已有")
    info, res, kills, changes = analyse(path)
    want = hint(stem) if named else None
    best = choose(split_rounds(kills, changes), want, named)
    lost = sum(b - a for a, b in res.holes + res.damaged) + res.start
    unread = "；原片有 %.0f 秒是坏的或没读到" % lost if lost >= 1 else ""
    if not best:
        return Result("没剪", note="没认出你自己的击杀（回放里的提示没有黄边，认不出来）" + unread)
    n, at = count(best), [k.time for k in best]
    if not named and n < MIN_KILLS_UNNAMED:
        return Result("没剪", n, note="一回合最多 %d 杀" % n + unread)
    keys, dts = res.keys, res.dts
    if len(keys) > 3 and dts[0] < 0:            # 开头那一帧解码时间为负，拼接时会错位，跳过
        keys, dts = keys[1:], dts[1:]
    segs = cutter.segments(at, keys, info["end"], changes, res.damaged)
    if not segs:
        return Result("没剪", n, note="击杀都在原片坏掉的那一段里" + unread)
    cutter.cut(path, segs, dst, keys, dts, work)
    seconds = sum(b - a for a, b in segs)
    try:
        check(dst, info, seconds)
    except RuntimeError:
        files.remove(dst)
        raise
    cutter.contact_sheet(dst, segs, at, os.path.join(chk, stem + ".jpg"))
    for old in (".part.mp4", ".list.txt"):      # 旧版本没改名成功时留下的半成品
        if os.path.exists(dst + old):
            files.remove(dst + old)
    notes = ["分成 %d 段拼接" % len(segs)] if len(segs) > 1 else []
    if want and n != want:
        notes.append("名字写 %d 杀，认出 %d 杀" % (want, n))
    notes.append("原片 " + " + ".join("%d:%02d-%d:%02d" % (
        a // 60, a % 60, b // 60, b % 60) for a, b in segs))
    return Result("剪好", n, seconds, os.path.getsize(dst) / 1e9, "；".join(notes) + unread)
