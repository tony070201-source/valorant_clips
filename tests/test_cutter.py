# -*- coding: utf-8 -*-
"""剪和存：原画质、接口干净、原片不动，文件被别的软件占住也能存好。"""
import hashlib
import os
import shutil
import threading
import time

import numpy as np
import pytest

import fake
from clipper import cutter, files, highlights, reader


def md5(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def folders(tmp_path):
    base = tmp_path / "captures"
    out, chk = base / "Highlights", base / "Highlights" / "_check"
    chk.mkdir(parents=True)
    return str(base), str(out), str(chk), files.workdir(str(base), str(out))


def test_one_recording_from_start_to_end(match, tmp_path):
    base, out, chk, work = folders(tmp_path)
    before = md5(match)
    r = highlights.do_one(match, out, chk, work, True)
    assert (r.state, r.kills) == ("剪好", 3), r.note            # 名字写 3k，剪的是有 3 杀的那一回合
    clip = os.path.join(out, "Valorant 2026.01.01 jett 3k - highlight.mp4")
    rows = reader.packets(clip, [])
    dts = [q for _, q, _, _ in rows]
    assert np.diff(dts).min() > 0                             # 解码时间一直往前，不重叠
    assert abs(reader.probe(clip)["dur"] - r.seconds) < .3
    assert os.path.exists(os.path.join(chk, "Valorant 2026.01.01 jett 3k.jpg"))
    assert md5(match) == before                               # 原片一个字节都没动
    assert os.listdir(work) == []                             # 临时文件都收拾干净
    assert highlights.do_one(match, out, chk, work, True).state == "已有"


def test_removes_the_dead_time_between_kills(match, tmp_path):
    _, out, _, work = folders(tmp_path)
    info, res, kills, _ = highlights.analyse(match)
    segs = cutter.segments([kills[0].time, kills[-1].time], res.keys, info["end"])
    assert len(segs) == 2 and segs[0][1] < 12.5 < 21 < segs[1][0]
    dst = os.path.join(out, "x.mp4")
    cutter.cut(match, segs, dst, res.keys, res.dts, work)
    want = sum(b - a for a, b in segs)
    highlights.check(dst, info, want)
    t = np.array(sorted(p for _, _, p, _ in reader.packets(dst, [])))
    assert np.diff(t).max() < .2                              # 接口处画面不停顿


@pytest.mark.parametrize("gap, pieces", [(3, 1), (10, 1), (21, 1), (22, 2)])
def test_stays_continuous_unless_the_pause_is_long(gap, pieces):
    """击杀前留 6 秒、后留 5.5 秒；中间空着超过 10 秒才剪掉"""
    segs = cutter.segments([20.0, 20.0 + gap], np.arange(0, 80, .25), 80.0)
    assert len(segs) == pieces
    assert segs[0][0] == 14.0 and segs[-1][1] == 20.0 + gap + 6.0


def test_never_cuts_from_the_damaged_part(damaged, tmp_path):
    _, out, chk, work = folders(tmp_path)
    info, res, kills, _ = highlights.analyse(damaged)
    segs = cutter.segments([k.time for k in kills[:3]], res.keys, info["end"])
    assert segs[0][0] >= 4.0                                  # 第一杀前 4 秒有一部分是坏的，从好的地方开始
    assert highlights.do_one(damaged, out, chk, work, True).state == "剪好"


def test_goes_around_a_damaged_stretch_in_the_middle(match, tmp_path):
    """坏的那段在两杀中间：两边各剪一段，坏画面不能进成品"""
    p = str(tmp_path / "Valorant 2026.01.03 jett 3k.mp4")
    shutil.copy(match, p)
    fake.damage(p, 10.4, since=9.2)
    _, out, chk, work = folders(tmp_path)
    info, res, kills, _ = highlights.analyse(p)
    assert res.start < .1 and len(res.damaged) == 1 and res.holes == []
    x, y = res.damaged[0]
    assert 7.6 < x <= 9.2 and 10.4 <= y < 11.9
    segs = cutter.segments([k.time for k in kills[:3]], res.keys, info["end"], (), res.damaged)
    assert len(segs) == 2 and segs[0][1] <= x + .01 and segs[1][0] >= y - .01
    r = highlights.do_one(p, out, chk, work, True)
    assert (r.state, r.kills) == ("剪好", 3), r.note


def test_kills_inside_a_damaged_stretch_are_left_out():
    keys = np.arange(0, 60, .25)
    segs = cutter.segments([10.0, 20.0, 40.0], keys, 60.0, (), [(18.0, 22.0)])
    assert segs == [[4.0, 15.5], [34.0, 46.0]]
    assert cutter.segments([20.0], keys, 60.0, (), [(18.0, 22.0)]) == []


def test_a_broken_clip_is_not_accepted(damaged):
    info = reader.probe(damaged)
    with pytest.raises(RuntimeError, match="成品检查没通过"):
        highlights.check(damaged, info, info["dur"])


def test_refuses_nonsense_cut_points(match, tmp_path):
    _, out, _, work = folders(tmp_path)
    keys = np.array([0.0, 1.0, 2.0])
    with pytest.raises(RuntimeError, match="剪切点不对"):
        cutter.cut(match, [[2.0, 1.0]], os.path.join(out, "x.mp4"), keys, keys, work)
    assert os.listdir(work) == [] and not os.path.exists(os.path.join(out, "x.mp4"))


def test_temporary_files_stay_out_of_the_synced_folder(tmp_path):
    base, out, _, work = folders(tmp_path)
    assert not os.path.abspath(work).startswith(os.path.abspath(base) + os.sep)
    assert os.stat(work).st_dev == os.stat(out).st_dev
    left = os.path.join(work, "old.part")
    open(left, "w").close()
    files.workdir(base, out)
    assert not os.path.exists(left)                           # 上次中途关掉留下的，清掉


def test_waits_while_another_program_holds_the_file(monkeypatch):
    calls = []

    def busy():
        calls.append(1)
        if len(calls) < 4:
            raise PermissionError(13, "WinError 32")
        return "ok"
    monkeypatch.setattr(time, "sleep", lambda s: None)
    assert files.patiently(busy) == "ok" and len(calls) == 4


def test_gives_up_with_the_real_error(tmp_path):
    def busy():
        raise PermissionError(13, "WinError 32")
    with pytest.raises(PermissionError):
        files.patiently(busy, seconds=.2)
    files.remove(str(tmp_path / "missing"))                   # 删不掉不报错，免得盖住真正的错误


@pytest.mark.skipif(os.name != "nt", reason="只有 Windows 会锁住打开的文件")
def test_real_windows_lock(tmp_path):
    src, dst = tmp_path / "a.part", tmp_path / "a.mp4"
    src.write_bytes(b"x" * 100)
    held = open(src, "rb")                                    # 像网盘那样打开着不放
    with pytest.raises(PermissionError):
        os.replace(src, dst)
    threading.Timer(1.0, held.close).start()
    files.move(str(src), str(dst))
    assert dst.read_bytes() == b"x" * 100 and not src.exists()
