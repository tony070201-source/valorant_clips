# -*- coding: utf-8 -*-
"""剪和存：原画质、接口干净、原片不动，文件被别的软件占住也能存好。"""
import hashlib
import os
import shutil
import subprocess
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

import fake
from clipper import cutter, files, highlights, reader, scan
from clipper.killfeed import Kill
from conftest import NAMES, TWO


def md5(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def test_one_recording_from_start_to_end(match, place):
    before = md5(match)
    r = highlights.do_one(match, True, place.job)
    assert (r.state, r.kills) == ("剪好", 3), r.note            # 名字写 3k，剪的是有 3 杀的那一回合
    clip = os.path.join(place.out, "Valorant 2026.01.01 jett 3k - highlight.mp4")
    dts = [q for _, q, _, _ in reader.packets(clip, [])]
    assert np.diff(dts).min() > 0                             # 解码时间一直往前，不重叠
    assert abs(reader.probe(clip)["dur"] - r.seconds) < .3
    assert os.path.exists(os.path.join(place.check, "Valorant 2026.01.01 jett 3k.jpg"))
    assert md5(match) == before                               # 原片一个字节都没动
    assert os.listdir(place.work) == []                       # 临时文件都收拾干净
    assert highlights.do_one(match, True, place.job).state == "已有"


def test_every_round_gets_a_file_of_its_own(two_rounds, place):
    assert highlights.finished(TWO, place.out) == []
    r = highlights.do_one(two_rounds, False, place.job)
    assert (r.state, r.kills, r.files) == ("剪好", 3, 2) and "剪成 2 个" in r.note and "3k 1 处" in r.note and "1tap 1 处" in r.note
    assert highlights.finished(TWO, place.out) == NAMES and highlights.do_one(two_rounds, False, place.job).state == "已有"
    long = [reader.probe(os.path.join(place.out, n))["dur"] for n in NAMES]
    assert r.gb == sum(os.path.getsize(os.path.join(place.out, n)) for n in NAMES) / 1e9
    assert abs(long[0] - 21.5) < .6 and abs(long[1] - 6) < .6 and abs(sum(long) - r.seconds) < .3     # 0 到 21.5 秒、23 到 29 秒
    assert sorted(os.listdir(place.check)) == [TWO + " (1 of 2).jpg", TWO + " (2 of 2).jpg"]
    assert highlights.recall(two_rounds, False, place.job)[:5] == r[:5]                               # 清单丢了，补上的一样
    conf = dict(place.conf, one_tap=False)
    assert "以前的设置" in highlights.recall(two_rounds, False, place.job._replace(conf=conf)).note


def test_a_name_with_two_counts_gives_two_files(two_rounds, place):
    """自己起的名字里写了两个数的，一个回合一个文件，和没改过名的一样起名；只写了一个数的还是只有一个"""
    name = "Valorant 2026.01.01 jett 3k+1k"
    path = os.path.join(os.path.dirname(two_rounds), name + ".mp4")
    shutil.copyfile(two_rounds, path)
    r = highlights.do_one(path, True, place.job)
    assert (r.state, r.kills, r.files) == ("剪好", 3, 2) and "名字写" not in r.note and "剪成 2 个" in r.note
    names = [name + " (1 of 2) - 3k.mp4", name + " (2 of 2) - 1k.mp4"]
    assert highlights.finished(name, place.out) == names and highlights.do_one(path, True, place.job).state == "已有"
    assert abs(reader.probe(os.path.join(place.out, names[1]))["dur"] - 6) < .6
    clips = highlights.plan(scan.load(path, place.store, place.work)[0], True, place.conf)[0]
    say = lambda name, clips: highlights.describe([], True, dict(scan.load(path, place.store, place.work)[0], name=name), clips).note
    assert "名字写 3、2 杀，认出 3、1 杀" in say("jett 3k+2k", clips) and "名字写 4 杀，认出 3 杀" in say("jett 4k", clips[:1])


def test_goes_on_with_the_rounds_that_are_missing(two_rounds, place, monkeypatch):
    """剪到一半关掉了，或者有一个没剪成：好了的不重剪，只剪缺的那个"""
    real, tried = highlights.check, []

    def check(clip, path, info, segs):
        tried.append(segs[0][0])
        assert segs[0][0] > 10, "第一个坏了"
        return real(clip, path, info, segs)
    with monkeypatch.context() as m:
        m.setattr(highlights, "check", check)
        with pytest.raises(AssertionError, match="第一个坏了"):
            highlights.do_one(two_rounds, False, place.job)
    assert len(tried) == 2 and [n for n in os.listdir(place.out) if n.endswith(".mp4")] == NAMES[1:]           # 另一个照样剪
    second = os.path.join(place.out, NAMES[1])
    before = os.stat(second).st_mtime_ns
    assert highlights.finished(TWO, place.out) == []
    monkeypatch.setattr(cutter, "contact_sheet", lambda *a: False)
    r = highlights.do_one(two_rounds, False, place.job)
    assert (r.state, r.files) == ("剪好", 2) and highlights.finished(TWO, place.out) == NAMES and "截图没做出来" in r.note
    assert os.stat(second).st_mtime_ns == before


def test_a_contact_sheet_whichever_way_it_can_be_decoded(match, tmp_path, monkeypatch):
    """有的录像 CPU 解不出来，有的电脑没有显卡：一种办法不行就换下一种，都不行要说出来"""
    jpg, nothing = str(tmp_path / "a.jpg"), ["-hwaccel", "nothing"]
    monkeypatch.setattr(reader, "ways", lambda info, dense: [nothing])
    assert not cutter.contact_sheet(match, [[0.0, 10.0]], [5.0], jpg)
    monkeypatch.setattr(reader, "ways", lambda info, dense: [nothing, reader.CPU])
    assert cutter.contact_sheet(match, [[0.0, 10.0]], [5.0], jpg) and os.path.getsize(jpg) > 3000


def test_check_pictures_are_taken_right_after_each_kill(tmp_path, monkeypatch):
    """第一张在开头，最后一张在结尾，中间每次击杀一张"""
    asked = []
    monkeypatch.setattr(reader, "ways", lambda info, dense: [reader.CPU])
    monkeypatch.setattr(cutter, "run", lambda args: asked.extend(float(t) for o, t in zip(args, args[1:]) if o == "-ss") or (1, "", ""))
    cutter.contact_sheet("x.mp4", [[10.0, 20.0], [30.0, 40.0]], [12.0, 25.0, 33.0], str(tmp_path / "a.jpg"))
    begin, one, two, end = asked
    assert begin < 1 and .2 < one - 2.0 < .5 and .2 < two - 13.0 < .5 and 19 < end < 20


def test_knows_its_own_clips(tmp_path):
    def there(*names):
        for f in tmp_path.iterdir():
            f.unlink()
        for n in names:
            (tmp_path / n).write_bytes(b"")
        return highlights.finished("a", str(tmp_path))
    assert there("a - 3k.mp4") == ["a - 3k.mp4"] and there("a - 1tap + flick.mp4", "b - 3k.mp4") == ["a - 1tap + flick.mp4"]
    assert there("a 01 - 3k.mp4", "a - 3k.jpg", "a - other.mp4", "a (1 of 2) - 3k.mp4", "a (3 of 3) - 3k.mp4") == []
    assert there("a (2 of 2) - 3k.mp4", "a (1 of 2) - 4k.mp4") == ["a (1 of 2) - 4k.mp4", "a (2 of 2) - 3k.mp4"]
    many = ["a (%d of 11) - flick.mp4" % i for i in range(1, 12)]
    assert there(*many) == many and there(*many[1:]) == [] and there("a - highlight.mp4") == ["a - highlight.mp4"]
    assert there("a (1 of 2) - 3k.mp4", "a - 4k.mp4") == ["a - 4k.mp4"]                              # 改了设置以后剪成了一个
    assert there("a (1 of 2) - highlight.mp4", "a (2 of 2) - highlight.mp4") == []                   # 那是两个自己起了这种名字的录像


def test_removes_the_dead_time_between_kills(match, place):
    r, kills = place.examine(match)
    segs = place.segments(r, [kills[0], kills[-1]])
    assert len(segs) == 2 and segs[0][1] < 12.5 < 21 < segs[1][0]
    dst = os.path.join(place.out, "x.mp4")
    cutter.cut(match, segs, dst, r["keys"], r["dts"], place.work)
    highlights.check(dst, match, r["info"], segs)


def times(path, which):
    return np.array(sorted(p for _, _, p, _ in reader.packets(path, [], which=which)))


@pytest.fixture
def scattered(match, tmp_path):
    return fake.scatter(match, str(tmp_path / "Valorant 2026.01.04 jett 3k.mp4"))


@pytest.mark.parametrize("which", ["v:0", "a:0"])
def test_keeps_every_picture_and_sound_up_to_the_cut(scattered, place, which):
    """画面和声音在文件里前后差将近 1 秒，也不能在接口和结尾少一截"""
    r, kills = place.examine(scattered)
    segs = [[2.0, 9.0], [14.0, 16.5], [22.0, 31.0]]
    dst = os.path.join(place.out, "x.mp4")
    cutter.cut(scattered, segs, dst, r["keys"], r["dts"], place.work)
    source, want, off = times(scattered, which), [], 0.0
    half = 0 if which == "v:0" else 512 / 48000.0              # 声音一包有 21 毫秒长，中间那一刻在里面的才算
    for a, b in segs:
        want += list(off + source[(source + half >= a - .001) & (source + half < b - .001)] - a)
        off += b - a
    got = times(dst, which)
    assert len(got) == len(want) and np.ptp(got - want) < .002 and abs(got[0] - want[0]) < .025
    assert np.diff([q for _, q, _, _ in reader.packets(dst, [], which=which)]).min() > 0
    highlights.check(dst, scattered, r["info"], segs)


def test_notices_when_a_piece_lost_its_end(scattered, place, monkeypatch):
    r, _ = place.examine(scattered)
    segs, dst = [[2.0, 9.0], [22.0, 31.0]], os.path.join(place.out, "x.mp4")
    monkeypatch.setattr(cutter, "MORE", -.001)                 # 读到切点就停
    cutter.cut(scattered, segs, dst, r["keys"], r["dts"], place.work)
    with pytest.raises(RuntimeError, match="少了"):
        highlights.check(dst, scattered, r["info"], segs)


@pytest.mark.parametrize("way, first", [
    (["-c", "copy", "-bsf:v", "noise=amount=0:drop='between(pts*tb,6.3,6.7)'"], 0),
    (["-vf", "select='not(between(t,6.3,6.7))'", "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "ultrafast", "-bf", "2", "-g", "4", "-c:a", "copy"], .1),
])
def test_a_recording_that_stutters_by_itself_is_fine(match, place, tmp_path, way, first):
    """原片里本来就缺了几张画面，不是剪坏的。有 B 帧的，剪出来的画面不是从 0 秒开始，也不会算错"""
    p = str(tmp_path / "Valorant 2026.01.05 jett 3k.mp4")
    fake._ff(["-i", match] + way + [p])
    r, _ = place.examine(p)
    dst = os.path.join(place.out, "x.mp4")
    cutter.cut(p, [[2.0, 9.0]], dst, r["keys"], r["dts"], place.work)
    assert np.diff(times(dst, "v:0")).max() > .3 and first <= reader.begins(dst) < first + .1
    highlights.check(dst, p, r["info"], [[2.0, 9.0]])


KEYS = np.arange(0, 80, .25)


def over(*ends):
    """这几个时候分出了输赢，都是过了 6.75 秒才到下一回合"""
    return {c: c + 6.75 for c in ends if c}


@pytest.mark.parametrize("gap, pieces", [(3, 1), (10, 1), (13, 1), (17.5, 1), (18, 2), (22, 2)])
def test_cuts_out_the_middle_when_two_kills_are_far_apart(gap, pieces):
    """两杀隔 10 秒以内一直连着；更久就只留前一杀后 5.5 秒、后一杀前 6 秒。能剪掉的不超过 6 秒就不剪，跳一下像是卡了"""
    segs = cutter.segments([([20.0, 20.0 + gap], False)], KEYS, 80.0)
    assert segs == ([[14.0, 26.0 + gap]] if pieces == 1 else [[14.0, 25.5], [14.0 + gap, 26.0 + gap]])


@pytest.mark.parametrize("fired, stop, go", [
    ([(19.5, 20.0), (39.5, 40.0)], 22.0, 37.5),
    ([(19.5, 23.0), (39.5, 40.0)], 25.0, 37.5),                       # 打死他以后还在打别人
    ([(19.5, 20.0), (22.0, 29.0), (39.5, 40.0)], 31.0, 37.5),         # 一口气打的，打到什么时候都留完
    ([(19.5, 20.0), (36.0, 37.0), (38.5, 40.0)], 22.0, 34.0),         # 打了一阵才打死他，从第一枪算起
    ([(19.5, 20.0), (25.0, 25.25), (35.5, 35.75), (39.5, 40.0)], 27.25, 33.5),        # 平时会留的那几秒里开的枪，都看得到
    ([(19.5, 20.0), (32.0, 33.0), (34.5, 35.0), (39.5, 40.0)], 22.0, 30.0),           # 停不到 2 秒的是一口气打的，
    ([(19.5, 20.0), (31.0, 31.5), (34.5, 35.0), (39.5, 40.0)], 22.0, 32.5),           # 停得更久的不是
    ([(19.5, 20.0), (29.0, 30.0), (39.5, 40.0)], 22.0, 37.5),         # 隔得很久的，半路开了几枪没打死人，不要
    ([(12.0, 18.0), (39.5, 40.0)], 25.5, 37.5), ([(19.5, 20.0), (41.0, 42.0)], 22.0, 34.0), ([], 25.5, 34.0),    # 没看到开枪的那一边照平时的
])
def test_walking_between_two_kills_is_left_out(fired, stop, go):
    """打完 2 秒就剪，下次开打以前 2 秒接上"""
    assert cutter.segments([([20.0, 40.0], False)], KEYS, 80.0, fired=fired) == [[14.0, stop], [go, 46.0]]


@pytest.mark.parametrize("gap, fired, pieces", [
    (10, [(20.0, 20.0), (30.0, 30.0)], 1), (10.5, [(20.0, 20.0), (30.5, 30.5)], 2),            # 10 秒以内怎么都连着
    (10.5, [(20.0, 20.5), (30.5, 30.5)], 1), (13, [(20.0, 22.0), (31.0, 33.0)], 1),            # 没在打的不到 6 秒
    (17.5, [(20.0, 20.0), (28.0, 29.0), (37.5, 37.5)], 1), (17.5, [(20.0, 20.0), (37.5, 37.5)], 2),       # 半路还在打别人
    (18, [(20.0, 20.0), (28.0, 29.0), (38.0, 38.0)], 2),
])
def test_a_jump_must_be_worth_it(gap, fired, pieces):
    """剪掉的不超过 6 秒就不剪；隔得不算久、半路又开了枪的，也不剪掉那几枪"""
    assert len(cutter.segments([([20.0, 20.0 + gap], False)], KEYS, 80.0, fired=fired)) == pieces


def test_other_rules_do_not_care_about_the_shots():
    """残局、一整个技能还是不剪；第一杀前面和最后一杀后面留的也不变"""
    fired = [(20.0, 20.0), (50.0, 50.0), (53.0, 59.0)]
    assert cutter.segments([([20.0, 50.0], False, [(20.0, 50.0)])], KEYS, 80.0, fired=fired) == [[14.0, 56.0]]
    assert cutter.segments([([20.0, 50.0], False)], KEYS, 80.0, fired=fired) == [[14.0, 22.0], [48.0, 56.0]]
    assert cutter.segments([([20.0, 50.0], False)], KEYS, 80.0, {}, [(21.0, 24.0)], fired=fired) == [[14.0, 21.0], [48.0, 56.0]]
    assert cutter.segments([([20.0, 50.0], False)], KEYS, 80.0, fired=[(5.0, 70.0)]) == [[14.0, 56.0]]       # 从头打到尾
    assert cutter.segments([([20.0, 28.0], False)], KEYS, 80.0, {}, [(23.0, 24.0)], fired=[(20.0, 20.0), (28.0, 28.0)]) \
        == [[14.0, 23.0], [24.0, 34.0]]                       # 隔不到 10 秒的，中间只少了坏画面


def calm(*noisy, cast=(), talk=(), reloads=(), level=-5, fired=((20.0, 20.0), (50.0, 50.0)), kills=(20.0, 50.0), scenes=None,
         keys=KEYS, damaged=(), deaths=(), back={}, **timing):
    """两杀隔 30 秒，本来留 [14, 22] 和 [48, 56]。noisy: 这几段里有声音，level 分贝，别的时候很静；
    cast、talk、reloads: 在放技能、有人在说话、在换弹的几段"""
    loud = [-40] * 800
    for a, b in noisy:
        loud[int(round(a * 10)):int(round(b * 10))] = [level] * int(round((b - a) * 10))
    return cutter.segments(scenes or [(list(kills), False)], keys, 80.0, {}, damaged, dict(cutter.TIMING, **timing), deaths,
                           fired=fired, talk=talk, loud=loud, cast=cast, reloads=reloads, back=back)


@pytest.mark.parametrize("noisy, cast, stop, go", [
    ([], [], 22.0, 48.0),
    ([(20.0, 23.5)], [], 23.75, 48.0), ([(20.0, 23.6)], [], 24.0, 48.0),          # 停下来以前那 0.3 秒是静的
    ([(46.0, 49.0)], [], 22.0, 45.75), ([(45.9, 49.0)], [], 22.0, 45.5),          # 接上以后那 0.3 秒也是
    ([(20.0, 23.5), (46.0, 49.0)], [], 23.75, 45.75),
    ([(22.0, 26.0), (45.0, 48.0)], [], 22.0, 48.0),                               # 剪掉的那一边再响也听不到
    ([(19.0, 21.8)], [], 22.25, 48.0), ([(48.2, 49.0)], [], 22.0, 47.75),
    ([(20.0, 21.5), (21.8, 23.0)], [], 21.75, 48.0),                              # 往前一点就有静的，不用往后等
    ([(20.0, 30.0), (40.0, 50.0)], [], 22.0, 48.0),                               # 3.5 秒里一直有声音的，照本来的剪
    ([(20.0, 25.2)], [], 25.5, 48.0), ([(20.0, 25.3)], [], 22.0, 48.0),           # 最多多留 3.5 秒
    ([(44.8, 49.0)], [], 22.0, 44.5), ([(44.7, 49.0)], [], 22.0, 48.0),
    ([], [(21.0, 23.25)], 23.25, 48.0), ([], [(46.5, 48.75)], 22.0, 46.5),        # 正在放技能，画面里的动画也不断开
    ([], [(21.75, 23.25)], 21.75, 48.0), ([], [(46.0, 48.25)], 22.0, 48.25),      # 离哪头近就剪在哪头
])
def test_cuts_where_it_is_calm(noisy, cast, stop, go):
    """中间剪掉的，两头挪到没有声音、也没在放技能的时候；成品从哪里开始、到哪里结束不变。
    有人说得很轻、听着不响的，也等他说完，和放技能一样"""
    assert calm(*noisy, cast=cast) == calm(*noisy, talk=cast) == [[14.0, stop], [go, 56.0]]
    assert calm(*noisy, cast=cast, calm=0) == [[14.0, 22.0], [48.0, 56.0]]


def test_waiting_must_be_worth_it():
    """多看一秒走路，要能静 3 分贝以上"""
    assert calm((20.0, 23.4), level=-18) == [[14.0, 22.0], [48.0, 56.0]]          # 只比静的时候响 4 分贝
    assert calm((20.0, 23.4), level=-16) == [[14.0, 23.75], [48.0, 56.0]]
    assert calm((20.0, 22.7), level=-18) == [[14.0, 23.0], [48.0, 56.0]]


def test_halfway_counts_as_much_as_thirty_decibels():
    """技能放到一半、话说到一半又有声音的，几样放在一起比。换弹没那么要紧：等一下就好的才等"""
    assert calm((20.0, 21.7), (24.0, 26.0), level=-12, cast=[(21.2, 24.0)]) == [[14.0, 24.0], [48.0, 56.0]]
    assert calm((20.0, 21.5), (22.7, 26.0), level=-10, cast=[(21.0, 25.6)]) == [[14.0, 22.0], [48.0, 56.0]]
    for more in dict(cast=[(21.0, 25.25)]), dict(talk=[(21.0, 25.25)]):
        assert calm((24.0, 26.0), level=-2, **more) == [[14.0, 25.25], [48.0, 56.0]]        # 多看 3.25 秒，还响 20 分贝，也比断在半路好
        assert calm((24.0, 26.0), level=-1, **more) == [[14.0, 22.0], [48.0, 56.0]]
    assert calm(reloads=[(21.0, 25.25)]) == [[14.0, 25.25], [48.0, 56.0]] and calm(reloads=[(21.0, 25.5)]) == [[14.0, 22.0], [48.0, 56.0]]
    assert calm(cast=[(21.0, 25.5)], talk=[(21.0, 24.0)]) == [[14.0, 25.5], [48.0, 56.0]]
    assert calm(talk=[(21.0, 24.0), (24.4, 30.0)], reloads=[(23.0, 26.0)]) == [[14.0, 24.0], [48.0, 56.0]]        # 两句话中间，正好在换弹


def test_every_cut_of_a_clip_is_calm():
    far = dict(kills=(20.0, 45.0, 70.0), fired=((20.0, 20.0), (45.0, 45.0), (70.0, 70.0)))
    assert calm(**far) == [[14.0, 22.0], [43.0, 47.0], [68.0, 76.0]]
    assert calm((45.0, 48.5), **far) == [[14.0, 22.0], [43.0, 48.75], [68.0, 76.0]]


def test_no_kill_is_lost_to_a_calm_moment():
    """把打完、开打以前留的时间改得很短的，也不会挪到击杀的那一头去"""
    assert calm((20.0, 26.0), rest=0) == [[14.0, 20.0], [50.0, 56.0]]
    assert calm((44.3, 50.4), rest=0) == [[14.0, 20.0], [50.0, 56.0]]
    assert calm((20.1, 26.0), (44.3, 50.4), rest=.25) == [[14.0, 20.25], [49.75, 56.0]]


def test_no_waiting_after_his_own_death():
    """两处高光中间自己死了：死后 3.5 秒就停，再响也不等。前一处高光以前死的不算"""
    apart = dict(scenes=[([20.0], False), ([50.0], False)])
    assert calm((20.0, 26.7), deaths=[21.0], **apart) == [[14.0, 24.5], [44.0, 56.0]]
    assert calm((24.3, 26.7), deaths=[21.0], **apart) == [[14.0, 24.25], [44.0, 56.0]]          # 早一点就静的，还是早一点
    assert calm((20.0, 27.7), deaths=[12.0], **apart) == [[14.0, 28.0], [44.0, 56.0]]


def test_key_frames_far_apart():
    """附近没有合适的关键帧，就照本来的剪"""
    assert calm((20.0, 23.4), keys=[0, 15, 30, 45, 60, 75]) == [[0.0, 22.0], [45.0, 56.0]]


def test_a_short_pause_without_a_calm_moment_stays():
    """中间本来只剪掉 7 秒：挪了以后剪不到 6 秒的地方不能选；两头怎么剪都很响的，干脆不剪"""
    short = dict(kills=(20.0, 31.0), fired=((20.0, 20.0), (31.0, 31.0)))
    assert calm(**short) == [[14.0, 22.0], [29.0, 37.0]]
    assert calm((20.0, 22.4), **short) == [[14.0, 22.75], [29.0, 37.0]]
    assert calm((20.0, 23.4), **short) == [[14.0, 22.0], [29.0, 37.0]]
    assert calm((20.0, 23.4), (28.0, 31.0), **short) == [[14.0, 37.0]]
    assert calm((20.0, 23.4), (28.0, 31.0), level=-15, **short) == [[14.0, 21.5], [27.75, 37.0]]        # 不算很响的还是剪
    for died, segs in ((21.0, [[14.0, 21.5], [27.75, 37.0]]), (19.75, [[14.0, 21.5], [27.75, 37.0]]), (19.25, [[14.0, 37.0]]), (31.5, [[14.0, 35.0]])):
        assert calm((20.0, 23.4), (28.0, 31.0), deaths=[died], **short) == segs      # 中间死过的一定剪；第一杀以前、第二杀以后死的不算
    assert calm((20.0, 23.4), (25.5, 30.0), kills=(20.0, 30.0), fired=()) == [[14.0, 36.0]]             # 本来就不剪的，不会变成要剪
    assert calm(kills=(20.0, 30.5), fired=((20.0, 20.0), (30.0, 30.0))) == [[14.0, 36.5]]


def test_calm_moments_are_only_for_what_is_left_out():
    """坏画面两边、没有声音的录像、只有一段的，都和以前一样"""
    assert calm((20.0, 23.4), (46.0, 49.0), damaged=[(30.0, 32.0)]) == [[14.0, 22.0], [48.0, 56.0]]
    assert calm((10.0, 60.0), kills=(20.0, 28.0)) == [[14.0, 34.0]]
    assert cutter.segments([([20.0, 50.0], False)], KEYS, 80.0, fired=[(20.0, 20.0), (50.0, 50.0)], cast=[(21.0, 23.25)]) == [[14.0, 23.25], [48.0, 56.0]]


def test_ten_seconds_are_counted_from_kill_to_kill():
    """留得再短，10 秒以内也不剪开；每两杀之间单独看"""
    t = dict(cutter.TIMING, before=2.0, after=1.0)
    assert cutter.segments([([20.0, 30.0, 40.5], False)], KEYS, 80.0, timing=t) == [[18.0, 31.0], [38.5, 46.5]]


def test_a_short_damaged_stretch_is_not_bridged():
    """坏掉的不到 1 秒，也要绕开，不能因为短就连过去"""
    assert cutter.segments([([20.0, 24.0], False)], KEYS, 80.0, {}, [(21.5, 22.25)]) == [[14.0, 21.5], [22.25, 30.0]]


def test_the_end_does_not_reach_into_a_damaged_stretch():
    """坏画面从最后一个好的关键帧算起。关键帧存下来只有 5 位小数，看着可能比它早一点点，
    终点不能因为这样就靠到坏画面后面的那一个上去"""
    last = 21 + 1 / 3
    for good in (22.25, 23.25):
        keys = sorted([k for k in KEYS if k < last or k >= good] + [round(last, 5)])
        segs = cutter.segments([([20.0, 24.5], False)], keys, 80.0, {}, [(last, good)])
        assert segs == [[14.0, last], [good, 30.5]]
        keys = sorted([k for k in KEYS if k <= 21.25 or k > good] + [good + 4e-6])         # 起点也一样：恢复的那一刻晚了一点点
        assert cutter.segments([([20.0, 24.5], False)], keys, 80.0, {}, [(21.25, good)])[1] == [good + 4e-6, 30.5]


def test_the_end_is_after_the_last_key_frame():
    """录像最后不到两秒里没有关键帧了：照样停在该停的地方"""
    assert cutter.segments([([20.0], False)], KEYS[KEYS < 25.1], 80.0, {}) == [[14.0, 26.0]]
    assert cutter.segments([([20.0], False)], KEYS[KEYS < 25.1], 25.75, {}) == [[14.0, 25.75]]


def test_a_single_kill_is_cut_very_short():
    assert cutter.segments([([20.0], True)], KEYS, 80.0, over(21.0)) == [[17.0, 23.0]]


@pytest.mark.parametrize("talk, died, stop", [
    ([(21.0, 24.5)], [], 24.5), ([(21.0, 25.0)], [], 25.0), ([(18.0, 23.5), (24.0, 24.5)], [], 23.5),
    ([(21.0, 28.0)], [], 28.0), ([(21.0, 28.25)], [], 25.5),  # 5 秒还说不完的，等一半，见 test_somebody_who_talks_on_and_on
    ([(21.0, 22.75)], [], 23.0), ([(23.5, 24.5)], [], 23.0), ([], [], 23.0),        # 停下来的时候没人在说话
    ([(21.0, 25.0)], [20.25], 23.75), ([(21.0, 25.0)], [20.1], 23.75), ([(21.0, 25.0)], [19.75], 23.25), ([(21.0, 25.0)], [19.0], 25.0), ([(21.0, 25.0)], [22.0], 25.0),     # 死了的，最多到死后 3.5 秒
])
def test_nobody_is_cut_off_in_the_middle_of_a_sentence(talk, died, stop):
    """只有一杀的停下来的时候，队友正说到一半：最多再等 5 秒，让他说完"""
    assert cutter.segments([([20.0], True)], KEYS, 80.0, deaths=died, talk=talk) == [[17.0, stop]]


def test_five_seconds_are_the_most():
    """说到第 5 秒才说完的，也不会为了对齐关键帧再多等"""
    for end, stop in ((27.25, 28.0), (27.9, 28.0), (28.0, 28.0)):
        assert cutter.segments([([20.0], True)], np.arange(0, 80, 1.0), 80.0, talk=[(21.0, end)]) == [[17.0, stop]]
        assert cutter.segments([([20.0], True)], np.arange(1, 80, 2.0), 80.0, talk=[(21.0, end)]) == [[17.0, end]]


@pytest.mark.parametrize("talk, died, won, stop", [
    ([(25.0, 27.5)], [], [], 27.5), ([(25.0, 31.0)], [], [], 31.0), ([(25.0, 50.0)], [], [], 28.5),
    ([(21.0, 25.0)], [], [], 26.0), ([(26.5, 27.0)], [], [], 26.0),               # 停下来的时候没人在说话
    ([(25.0, 28.0)], [23.0], [], 26.5), ([(25.0, 28.0)], [21.0], [], 24.5),       # 自己死了的，还是死后 3.5 秒就停
    ([(25.0, 28.0)], [17.0], [], 28.0),                                           # 最后一杀以前死过的（又被救起来了），不算
    ([(26.0, 28.5)], [21.0], [23.0], 28.5), ([(26.0, 28.5)], [], [23.0], 29.75),  # 刚杀完就赢了的，死了也留到赢，话也等他说完，
    ([(26.0, 33.0)], [21.0], [23.0], 29.75),                                      # 可是不为了等他跟进下一回合
])
def test_the_end_of_every_clip_waits_for_the_sentence(talk, died, won, stop):
    """不止一杀的也一样：停下来的时候有人说到一半，最多再等 5 秒。说个不停的，也等他一半"""
    assert cutter.segments([([16.0, 20.0], False)], KEYS, 80.0, over(*won), won=won, deaths=died, talk=talk) == [[10.0, stop]]


@pytest.mark.parametrize("talk, stop", [
    ([], 29.75), ([(26.0, 28.5)], 29.75), ([(30.0, 32.0)], 29.75),
    ([(28.0, 31.5)], 31.5), ([(28.0, 34.1)], 34.1), ([(28.0, 34.75)], 34.75),      # 还在惊呼：最多再等 5 秒
    ([(28.0, 30.0)], 29.75), ([(29.6, 30.0)], 29.75),         # 最后一个字已经说完了，不为了一点尾音放进下一回合
    ([(28.0, 30.1)], 30.75),                                  # 话还没完的，进去了就至少放 1 秒，不会只闪一下
    ([(28.0, 30.74)], 30.75), ([(28.0, 30.8)], 30.8),
    ([(29.7, 30.3)], 30.75), ([(29.5, 32.4)], 32.4),          # 快换回合了才开口的，也是队友：等他说完
    ([(28.0, 30.3), (30.5, 32.0)], 32.0), ([(28.0, 30.3), (30.8, 32.0)], 30.75),      # 放完那 1 秒又有人说到一半的，也等他说完，还没开口的不等
    ([(28.0, 30.3), (30.5, 36.0)], 32.25), ([(28.0, 31.0), (31.5, 33.0)], 31.0),      # 一共还是最多 5 秒，说不完的只等一半
])
def test_stays_until_the_next_round_begins(talk, stop):
    """23 秒时分出输赢，自己还活着：留到下一回合开始以前的最后一张画面，不会为了对齐关键帧多带进来一张"""
    assert cutter.segments([([16.0, 20.0], False)], KEYS, 80.0, over(23.0), talk=talk) == [[10.0, stop]]
    assert cutter.segments([([16.0, 20.0], False)], np.arange(0, 80, 1.0), 80.0, over(23.0), talk=talk) == [[10.0, stop]]


def quiet_except(*noisy, level=0, rest=-40):
    """每 0.1 秒有多响：noisy 是很响的几段 [(从, 到)]，那时是 level 分贝，别的时候很安静"""
    loud = [rest] * 800
    for a, b in noisy:
        loud[round(a * 10):round(b * 10)] = [level] * round((b - a) * 10)
    return loud


@pytest.mark.parametrize("noisy, stop", [
    ([], 29.75), ([(27.0, 29.5)], 29.75), ([(29.8, 33.0)], 29.75),                # 停的时候已经静下来了，或者还没开始响
    ([(28.0, 32.0)], 32.3), ([(28.0, 31.0), (31.4, 33.0)], 31.3),                 # 还在开枪：放到静下来
    ([(28.0, 29.8)], 30.8), ([(28.0, 30.5)], 30.8), ([(28.0, 30.6)], 30.9),       # 放进下一回合了，就至少放 1 秒，不会只闪一下
    ([(28.0, 34.4)], 34.7), ([(28.0, 34.5)], 29.75), ([(28.0, 80.0)], 29.75),     # 5 秒里静不下来的，还是停在下一回合以前
])
def test_does_not_stop_in_the_middle_of_gunfire(noisy, stop):
    """本来 29.75 秒停。声音不能突然断掉，也不为了对齐关键帧再多放"""
    assert cutter.segments([([16.0, 20.0], False)], KEYS, 80.0, over(23.0), loud=quiet_except(*noisy)) == [[10.0, stop]]


def test_how_loud_is_too_loud_to_stop():
    def stop(loud, talk=(), scenes=[([16.0, 20.0], False)], **more):
        return cutter.segments(scenes, KEYS, more.pop("end", 80.0), more.pop("rounds", over(23.0)), loud=loud, talk=talk, **more)[-1][1]
    for level, end in ((-6, 29.75), (-5, 32.3)):              # 没那么响的，渐弱就够了
        assert stop(quiet_except((28.0, 32.0), level=level)) == end
    for rest, end in ((-11, 29.75), (-12, 32.3)):             # 轻不了多少的，不值得往后放
        assert stop(quiet_except((28.0, 32.0), rest=rest)) == end
    shots = quiet_except((28.0, 31.0))
    for x, level, end in ((33.0, -17, 31.3), (33.0, -15, 33.3), (34.0, -14, 31.3), (34.0, -12, 34.3)):          # 多等一秒，要能再轻 3 分贝才值得
        assert stop([level if 310 <= i < x * 10 else v for i, v in enumerate(shots)]) == end
    assert stop(shots, talk=[(31.1, 33.0)]) == 33.0           # 静下来了，可是有人话说到一半
    assert stop(shots, talk=[(28.0, 30.9)]) == 31.3           # 他说完了，枪声还没停
    assert stop(shots, damaged=[(31.2, 40.0)]) == stop(shots, end=31.2) == 29.75            # 后面的画面坏了、录像完了，来不及静下来
    assert stop(shots, damaged=[(31.4, 40.0)]) == stop(shots, end=31.4) == 31.3
    assert stop(quiet_except((28.0, 29.3)), end=29.25) == 29.25              # 还没到该停的时候，录像就完了
    single = quiet_except((22.0, 24.0))                       # 只有一杀的也一样；自己死了的，还是死后 3.5 秒就停
    assert stop(single, scenes=[([20.0], True)], rounds={}) == 24.3
    assert stop(single, scenes=[([20.0], True)], rounds={}, deaths=[20.5]) == 23.0
    assert stop(quiet_except((20.0, 26.0)), rounds={}, deaths=[21.0]) == 24.5


def test_a_sentence_that_has_just_ended():
    """停的时候响的是有人说话，正好说完了：后面没声音，不算突然断掉，不用再放。说完了枪还在响的，放到静下来"""
    def stop(talk, *noisy):
        return cutter.segments([([16.0, 20.0], False)], KEYS, 80.0, over(23.0), talk=[talk], loud=quiet_except(*noisy))[-1][1]
    assert stop((27.0, 29.9), (28.0, 29.9)) == stop((27.0, 29.85), (28.0, 29.9)) == 29.75 and stop((27.0, 30.9), (28.0, 30.7)) == 30.9
    assert stop((27.0, 29.9), (28.0, 32.0)) == stop((27.0, 30.9), (28.0, 32.0)) == 32.3
    assert stop((27.0, 29.5), (28.0, 29.7)) == 29.75 and stop((27.0, 29.4), (28.0, 29.7)) == 30.8          # 早就说完了的，响的是别的


def test_what_begins_later_is_not_waited_for():
    """停下来以后才开口的，就算很响，成品里也听不到。说完以后还有别的在响的，放到静下来"""
    def stop(until, *talk, more=()):
        return cutter.segments([([16.0, 20.0], False)], KEYS, 80.0, over(23.0) if until == 29.75 else {23.0: until}, talk=talk,
                               loud=quiet_except(*[(round(a, 1), round(b - .2, 1)) for a, b in talk], *more))[-1][1]
    assert stop(29.72, (29.74, 31.7)) == 29.72 and stop(29.75, (27.0, 29.5), (29.9, 31.4)) == 29.75
    assert stop(29.75, (27.0, 30.9), (31.25, 32.0)) == 30.9
    assert stop(29.75, (27.0, 29.5), (30.1, 31.4), more=[(29.3, 30.1)]) == 31.5             # 说完以后还有别的在响


def test_the_end_does_not_move_into_gunfire():
    """结尾往后靠到关键帧，正好停在枪声里的，不靠：本来要停的时候并不响"""
    far, shots = np.arange(0, 80, 2.0), quiet_except((27.0, 31.0), rest=-8)
    assert cutter.segments([([20.5], False)], far, 80.0, loud=shots) == [[14.0, 26.5]]
    assert cutter.segments([([20.5], False)], far, 80.0, loud=quiet_except((29.0, 31.0), rest=-8)) == [[14.0, 28.0]]
    assert cutter.segments([([16.0, 20.0], False)], np.arange(.37, 80, .5), 80.0, deaths=[21.0], loud=quiet_except((24.6, 40.0), rest=-8))[-1][1] == 24.5


def test_somebody_who_talks_on_and_on():
    """等了 5 秒还没说完的：后一半里哪里安静就停在哪里。一点都不等，就听不到他们在惊呼了"""
    def stop(*calm, single=False, end=80.0, level=-13):
        loud = [level if any(a <= i / 10 < b for a, b in calm) else 0 for i in range(800)]
        return cutter.segments([([20.0], single)], KEYS, end, {} if single else over(23.0), talk=[(21.0, 60.0)], loud=loud)[-1][1]
    assert stop((32.0, 32.3)) == 32.3 and stop((32.0, 32.3), (33.0, 33.5)) == 32.3
    assert stop() == stop((34.5, 35.0)) == stop((29.4, 32.0)) == 32.25        # 哪里都一样响，就等一半；太晚的、太早的都不行
    assert stop((34.0, 34.3), level=-6) == 32.25 and stop((34.0, 34.3), level=-7) == 34.3        # 越往后，要越安静才值得
    assert stop((26.0, 26.3), single=True) == 26.3 and stop((25.0, 25.3), single=True) == stop(single=True) == 25.5
    assert stop((25.0, 25.3), single=True, end=27.0) == 27.0                 # 录像先完了的，放到录像结尾


@pytest.mark.parametrize("ends, until, stop", [
    (34.75, 41.5, 41.5), (35.25, 42.0, 26.0),                 # 15 秒以后才分出输赢的，不等那么久
    (18.0, 24.75, 24.75), (13.5, 20.25, 21.0),                # 分出输赢以后还打死了一个的，也留到下一回合以前；那一杀后面至少有 1 秒
    (13.0, 19.75, 21.0), (12.0, 18.75, 26.0),                 # 看着已经回到出生点了，差一眨眼的还算；更早的是上一回合的，和这一杀没关系
    (21.0, 79.75, 79.75), (21.0, 90.0, 80.0),                 # 录像先完了的，停在录像结尾
])
def test_which_round_the_last_kill_belongs_to(ends, until, stop):
    assert cutter.segments([([20.0], False)], KEYS, 80.0, {ends: until}) == [[14.0, stop]]


def test_a_single_kill_does_not_run_into_the_next_round_either():
    """只有一杀的停在击杀后 3 秒；那以前就是下一回合了的，停在下一回合以前。那时还有人在惊呼，一样等他说完"""
    for until, stop in ((26.0, 23.0), (22.5, 22.5), (20.25, 21.0)):
        assert cutter.segments([([20.0], True)], KEYS, 80.0, {until - 6.75: until}) == [[17.0, stop]]
    assert cutter.segments([([20.0], True)], KEYS, 80.0, {15.75: 22.5}, talk=[(21.0, 24.0)]) == [[17.0, 24.0]]


def test_the_second_of_the_next_round_may_take_longer():
    """5 秒以内说得完，可是进了下一回合还放不满 1 秒：多等一点，不能只闪一下，也不能不让他说完"""
    def stop(*talk, until=27.6, **timing):
        return cutter.segments([([20.0], True)], KEYS, 80.0, {20.85: until}, timing=dict(cutter.TIMING, **timing), talk=talk)[-1][1]
    assert stop((22.0, 28.0)) == 28.6 and stop((22.0, 27.8)) == 27.6 and stop((22.0, 26.9)) == 27.0
    assert stop((22.0, 28.6), until=27.8) == 28.8             # 5 秒到了还没说完，可是再一会就说完了
    assert stop((22.0, 40.0)) == 25.5                         # 说个不停的，照旧只等一半
    assert stop((22.0, 28.0), (28.3, 40.0)) == 28.0           # 他说完了，别人又说个不停：停在他说完的时候，不能回头把他那句切断
    assert stop((22.0, 28.0), (28.3, 28.9)) == 28.0 and stop((22.0, 27.0), (27.4, 27.9), until=26.5) == 27.9          # 5 秒以内说得完的照旧等
    assert stop((22.0, 28.0), talk=0) == 23.0


def test_an_ultimate_does_not_run_into_the_next_round():
    """整个大招都留着，头尾本来各多留一秒；下一回合开始了大招才没有的，停在那以前"""
    held = [([16.0, 20.0], False, [(12.0, 29.75)])]
    assert cutter.segments(held, KEYS, 80.0) == cutter.segments(held, KEYS, 80.0, over(5.0)) == [[10.0, 30.75]]
    assert cutter.segments(held, KEYS, 80.0, over(23.0)) == [[10.0, 29.75]]
    assert cutter.segments(held, KEYS, 80.0, over(23.0), talk=[(28.0, 31.5)]) == [[10.0, 31.5]]
    assert cutter.segments([([20.0, 40.0], False, [(20.0, 40.0)])], KEYS, 80.0, over(18.0)) == [[14.0, 46.0]]        # 比分认错了，两杀中间也不断开


def test_looking_at_something_else_is_left_out():
    """分出输赢以后切出去看网页、开菜单：停在那以前，有人在说话也不等，后来又回来了的也不接着放"""
    for back in 29.75, 27.0:
        assert cutter.segments([([20.0], False)], KEYS, 80.0, over(23.0), [(25.5, back)]) == [[14.0, 25.5]]
        assert cutter.segments([([20.0], False, [(18.0, 33.0)])], KEYS, 80.0, over(23.0), [(25.5, back)]) == [[14.0, 25.5]]
    twice = [([20.0, 34.0], False, [(18.0, 40.0)])]                                                # 后面还有一杀的，当然要接着放
    assert cutter.segments(twice, KEYS, 80.0, over(23.0), [(25.5, 27.0)]) == [[14.0, 25.5], [27.0, 41.0]]
    assert cutter.segments([([20.0], False)], KEYS, 80.0, over(23.0), [(25.5, 29.75)], talk=[(25.0, 32.0)]) == [[14.0, 25.5]]


@pytest.mark.parametrize("died, stop", [(24.0, 31.0), (23.25, 26.75), (22.0, 25.5)])
def test_dying_after_the_round_is_over_does_not_cut_a_sentence_off(died, stop):
    """23 秒时输了。输了以后才死的，不用管死后几秒；他一死就输了的、死了以后才输的，还是死后 3.5 秒就停"""
    assert cutter.segments([([20.0], False)], KEYS, 80.0, over(23.0), deaths=[died], talk=[(25.0, 31.0)]) == [[14.0, stop]]
    if died > 23:                                             # 赢了以后才死的，差得再少也不算
        assert cutter.segments([([20.0], False)], KEYS, 80.0, over(23.0), deaths=[died], won=[23.0], talk=[(25.0, 31.0)]) == [[14.0, 31.0]]


def test_a_kill_that_cannot_be_shown_does_not_count_for_the_sentence():
    """35 秒那一杀在坏画面里，剪不了：21 秒死了，还是死后 3.5 秒就停"""
    assert cutter.segments([([20.0, 35.0], False)], KEYS, 80.0, damaged=[(30.0, 40.0)], deaths=[21.0], talk=[(23.0, 26.0)]) == [[14.0, 24.5]]


def test_only_the_very_end_waits_for_the_sentence():
    """后面还有一处高光的，前一处不算结尾：停在哪里由 calm 挑"""
    timing = dict(cutter.TIMING, calm=0)
    assert cutter.segments([([20.0], False), ([60.0], False)], KEYS, 80.0, timing=timing, talk=[(25.0, 27.0), (65.0, 67.0)]) == [[14.0, 26.0], [54.0, 67.0]]


def test_whatever_decides_the_end_it_waits_for_the_sentence():
    """残局、整个技能要从头留到尾的，停的时候一样等人说完；前面的画面坏了就停在坏的以前"""
    long = [([20.0], False, [(18.0, 34.0)])]
    assert cutter.segments(long, KEYS, 80.0) == [[14.0, 35.0]]
    assert cutter.segments(long, KEYS, 80.0, talk=[(34.0, 36.5)]) == [[14.0, 36.5]]
    assert cutter.segments(long, KEYS, 80.0, talk=[(34.0, 36.5)], damaged=[(36.0, 40.0)]) == [[14.0, 36.0]]
    assert cutter.segments(long, KEYS, 80.0, talk=[(34.0, 36.5)], deaths=[21.0]) == [[14.0, 35.0]]       # 早就死了的，不等，也不往回缩
    assert cutter.segments([([20.0], False)], KEYS, 80.0, talk=[(25.0, 28.0)], damaged=[(26.0, 30.0)]) == [[14.0, 26.0]]
    assert cutter.segments([([20.0], False)], KEYS, 80.0, talk=[(25.0, 28.0)], damaged=[(5.0, 8.0)]) == [[14.0, 28.0]]


@pytest.mark.parametrize("talk, stop", [
    ([(26.5, 29.0)], 26.25), ([(26.25, 29.0)], 26.25), ([(24.0, 26.5), (26.875, 29.0)], 26.5),      # 停下来以后才开口：不往后靠到关键帧
    ([(27.0, 29.0)], 27.0), ([], 27.0), ([(26.0, 28.5)], 29.0),                                     # 不碍事的照旧
])
def test_the_next_sentence_is_not_begun(talk, stop):
    """关键帧隔得远的录像：不会为了对齐关键帧，带进来下一句话的开头"""
    assert cutter.segments([([20.25], False)], np.arange(0, 80, 1.0), 80.0, talk=talk) == [[14.0, stop]]


def test_scenes_that_touch_become_one_piece():
    assert cutter.segments([([20.0, 24.0, 28.0], False), ([36.0], True)], KEYS, 80.0) == [[14.0, 39.0]]
    assert cutter.segments([([20.0], True), ([32.25], True)], KEYS, 80.0) == [[17.0, 23.0], [29.25, 35.25]]
    assert cutter.segments([([20.0], True), ([32.0], True)], KEYS, 80.0) == [[17.0, 35.0]]


def test_the_seconds_can_be_changed():
    t = dict(cutter.TIMING, before=2.0, last=1.0)
    assert cutter.segments([([20.0], False)], KEYS, 80.0, timing=t) == [[18.0, 21.0]]
    t = dict(cutter.TIMING, min_skip=0)
    assert cutter.segments([([20.0, 32.0], False)], KEYS, 80.0, timing=t) == [[14.0, 25.5], [26.0, 38.0]]


@pytest.mark.parametrize("died, ends, stop", [
    (28.0, None, 31.5), (28.0, 33.0, 31.5),                   # 过一会儿才死的，留到死后 3.5 秒，不等输掉这一回合
    (21.0, None, 24.5), (21.0, 30.0, 24.5),                   # 马上就死了的也一样
    (22.0, 21.75, 25.5),                                      # 他是最后一个，一死就输了：看着可能是比分先变
    (32.0, None, 26.0), (32.0, 34.0, 35.5),                   # 十秒以后才死的，和平时一样，但也不超过死后 3.5 秒
    (32.0, 30.0, 36.75), (26.0, 24.0, 30.75), (19.0, None, 26.0),    # 分出输赢以后才死、打死他之前就死了：不管
])
def test_stops_soon_after_his_own_death(died, ends, stop):
    assert cutter.segments([([20.0], False)], KEYS, 80.0, over(ends), deaths=[died]) == [[14.0, stop]]


@pytest.mark.parametrize("first, stop", [(.9, 24.9), (1.1, 24.5), (0, 24.5)])
def test_a_distant_key_frame_does_not_show_more_of_his_team(first, stop):
    """关键帧隔得远的录像：不会为了对齐关键帧，放到死后 4 秒以外。队友那时说到一半也一样"""
    for talk in (), [(23.0, 27.0)]:
        got = cutter.segments([([20.0], False)], np.arange(first, 80, 2.0), 80.0, deaths=[21.0], talk=talk)
        assert got[-1][1] == pytest.approx(stop)


def test_a_slow_win_is_a_win_before_he_dies():
    """残局最后一杀 18 秒以后才赢，赢了以后才被炸死：不算死在这一回合里，照样等人说完"""
    clutch = [([16.0, 20.0], False, [(20.0, 44.75)])]
    for died, stop in (39.0, 47.5), (37.0, 44.75):
        assert cutter.segments(clutch, KEYS, 80.0, over(38.0), won=[38.0], deaths=[died], talk=[(43.0, 47.5)])[-1][1] == stop


@pytest.mark.parametrize("died, ends, stop", [
    (21.0, 24.25, 24.5), (21.0, 33.0, 24.5), (28.0, 29.0, 31.5), (28.0, 33.0, 31.5), (32.0, 34.0, 35.5),
    (21.0, 24.0, 27.5), (20.5, 21.0, 26.0),                   # 最后一杀以后 4 秒以内就赢了的
])
def test_a_round_won_after_his_death_is_not_waited_for(died, ends, stop):
    """自己死了以后是队友的视角，后来赢没赢都一样，留到死后 3.5 秒；刚杀完几秒就赢了的，才留到赢"""
    assert cutter.segments([([20.0], False)], KEYS, 80.0, over(ends), deaths=[died], won=[ends]) == [[14.0, stop]]


def test_two_quick_kills_and_dead_at_once():
    """前一杀后面该留的 5.5 秒，不能把结尾拖到死后 3.5 秒以外"""
    assert cutter.segments([([19.5, 20.0], False)], KEYS, 80.0, deaths=[20.5]) == [[13.5, 24.0]]
    assert cutter.segments([([19.5, 20.0], False)], KEYS, 80.0) == [[13.5, 26.0]]


def test_a_death_that_is_not_at_the_end():
    """死了以后被救活，又打死一个：前一杀后面还是留 5.5 秒。只剪几秒的，死没死都一样"""
    assert cutter.segments([([20.0, 50.0], False)], KEYS, 80.0, deaths=[21.0]) == [[14.0, 25.5], [44.0, 56.0]]
    assert cutter.segments([([20.0], True)], KEYS, 80.0, deaths=[19.75]) == [[17.0, 23.0]]


def test_a_kill_after_coming_back_begins_before_his_death():
    """死了开大招活过来才打死的（比如 Clove）：从死以前 6 秒放起，看得到是怎么死的、怎么活过来的。只剪几秒的，是死以前 3 秒"""
    def segs(*kills, died=55.0, short=False, **more):
        return cutter.segments([(list(kills), short)], KEYS, 80.0, deaths=[died], back={60.0: died}, **more)
    assert segs(60.0) == [[49.0, 66.0]] and segs(60.0, short=True) == [[52.0, 63.0]]
    assert segs(20.0, 60.0) == [[14.0, 25.5], [49.0, 66.0]]
    shots = lambda *t: dict(fired=[(x, x) for x in t])
    assert segs(20.0, 60.0, **shots(20.0, 54.0, 60.0)) == [[14.0, 22.0], [52.0, 66.0]]              # 死以前开过枪的，从第一枪以前 2 秒
    assert segs(20.0, 60.0, **shots(20.0, 58.0, 60.0)) == [[14.0, 22.0], [49.0, 66.0]]              # 活过来以后才开的枪不算
    close = dict(cutter.TIMING, before=2.0, after=1.0)
    assert segs(45.0, 60.0, timing=close) == [[43.0, 66.0]] and segs(44.0, 60.0, timing=close) == [[42.0, 45.0], [53.0, 66.0]]     # 隔多久，也算到死的那一下
    assert segs(44.75, 60.0, **shots(44.75, 55.0, 60.0)) == [[38.75, 46.75], [53.0, 66.0]]          # 10 秒也从死的时候算起
    assert segs(45.0, 60.0, **shots(45.0, 55.0, 60.0)) == [[39.0, 66.0]]
    assert segs(40.0, 60.0, **shots(40.0, 47.0, 54.0, 60.0)) == [[34.0, 66.0]]                      # 死以前还在打别人，剪不掉几秒的不剪
    assert segs(20.0, 60.0, 62.0, damaged=[(56.0, 57.0)]) == [[14.0, 25.5], [57.0, 68.0]]           # 坏画面还是要绕开
    both = [([20.0], False), ([60.0], True)]                                                       # 前一处高光还是停在它自己的结尾
    assert cutter.segments(both, KEYS, 80.0, deaths=[55.0], back={60.0: 55.0}) == [[14.0, 26.0], [52.0, 63.0]]


def test_a_death_that_is_shown_does_not_force_a_cut():
    """中间只剪得掉 7 秒，两头怎么剪都很响：不剪。他死的那一下在后一段里，剪掉的不是队友的视角"""
    noise, more = ((20.0, 23.4), (28.0, 31.0)), dict(kills=(20.0, 40.0), fired=((20.0, 20.0), (31.0, 31.0), (40.0, 40.0)), deaths=[31.0])
    assert calm(*noise, back={40.0: 31.0}, **more) == [[14.0, 46.0]]
    assert calm(back={40.0: 31.0}, **more) == [[14.0, 22.0], [29.0, 46.0]]


def test_some_stretches_are_never_cut():
    """残局、一整个技能：中间不剪，头尾各多留一秒，中间死没死都一样；坏画面还是要绕开"""
    whole = [(12.0, 52.0)]
    assert cutter.segments([([20.0, 50.0], False, whole)], KEYS, 80.0) == [[11.0, 56.0]]
    assert cutter.segments([([20.0, 35.0], False, whole)], KEYS, 80.0) == [[11.0, 53.0]]
    assert cutter.segments([([20.0, 35.0], False, whole)], KEYS, 80.0, deaths=[21.0]) == [[11.0, 53.0]]
    broken = cutter.segments([([20.0, 50.0], False, whole)], KEYS, 80.0, {}, [(30.0, 32.0)])
    assert broken == [[11.0, 30.0], [32.0, 56.0]]


def test_no_scraps_beside_a_damaged_stretch():
    """坏画面前后剩的那一秒不要；坏到录像结尾的，更不能往回找到坏画面前面去"""
    scene = [([20.0, 30.0], False, [(20.0, 30.0), (30.0, 41.0)])]
    assert cutter.segments(scene, KEYS, 80.0, {}, [(38.0, 40.5)]) == [[14.0, 38.0]]
    keys = [k for k in KEYS if k <= 38.0]
    assert cutter.segments(scene, keys, 41.5, {}, [(38.0, 41.5)]) == [[14.0, 38.0]]
    late = [([20.0], False, [(20.0, 30.0), (39.5, 44.0)])]     # 最后一个好的关键帧在坏画面前面
    assert cutter.segments(late, keys, 45.0, {}, [(38.0, 40.0)]) == [[14.0, 31.0]]
    assert cutter.segments([([20.0], False, [(10.0, 30.0)])], KEYS, 80.0, {}, [(10.5, 12.0)]) == [[12.0, 31.0]]


def test_says_why_nothing_was_cut():
    def why(*kills, **more):
        r = dict(kills=[dict(early=e) for e in kills], holes=[], damaged=[], start=0.0)
        return highlights.why_not(dict(r, **more), more.get("found", []))
    assert "没认出" in why() and "没录到" in why(True, True) and "有 2 次击杀" in why(True, False)
    assert "坏掉" in why(False, found=["3k"])
    assert why(False, start=54.0).endswith("原片有 54 秒是坏的或没读到")


def test_a_round_that_cannot_be_cut_is_no_clip(place):
    """改过名的，那几杀都在坏掉的那一段里：不留空的成品，说得出原因"""
    r = dict(name="jett 2k", kills=[scan.pack(Kill(t)) for t in (20.0, 22.0)], changes=[], won=[], until=[], away=[], deaths=[], held=[],
             fired=[], talk=[], loud=[], cast=[], reloads=[], keys=KEYS, dts=KEYS, damaged=[(15.0, 40.0)], holes=[], start=0.0, info=dict(end=80.0))
    clips, why, _, _ = highlights.plan(r, True, place.conf)
    assert clips == [] and "坏掉" in why
    (c,), why, _, _ = highlights.plan(dict(r, damaged=[(15.0, 21.0)]), True, place.conf)
    assert c.segs == [[21.0, 28.0]] and why == ""


def test_coming_back_is_only_for_modes_with_rounds(place):
    """死斗里死了都会重生，跟大招没关系：照样从击杀以前 6 秒开始"""
    r = dict(name="jett 2k", kills=[scan.pack(Kill(t)) for t in (30.0, 32.0)], changes=[], won=[], until=[], away=[], deaths=[22.0], held=[],
             fired=[], talk=[], loud=[], cast=[], reloads=[], keys=KEYS, dts=KEYS, damaged=[], holes=[], start=0.0, info=dict(end=80.0))
    for won, gun, start in ([], "vandal", 16.0), (None, "vandal", 24.0), ([], "", 24.0):          # 死后技能打死的，人还是死的
        (c,), _, _, _ = highlights.plan(dict(r, won=won, kills=[dict(k, gun=gun) for k in r["kills"]]), True, place.conf)
        assert c.segs == [[start, 38.0]]


def test_nothing_is_shown_of_what_he_looked_away_to(place):
    """23 秒分出输赢，25.6 秒切出去看网页，29.8 秒下一回合开始时才切回来：两边的成品都不带进网页"""
    r = dict(name="jett 2k", kills=[scan.pack(Kill(t)) for t in (18.0, 20.0)], changes=[23.0], won=[], until=[29.8], away=[[25.6, 29.8]],
             deaths=[], held=[], fired=[], talk=[], loud=[], cast=[], reloads=[], keys=KEYS, dts=KEYS, damaged=[], holes=[], start=0.0,
             info=dict(end=80.0))
    (c,), _, keys, dts = highlights.plan(r, True, place.conf)
    assert c.segs == [[12.0, 25.6]] and list(keys) == list(dts) == [k for k in KEYS if not 25.6 < k < 29.8]
    (c,), _, _, _ = highlights.plan(dict(r, kills=[scan.pack(Kill(t)) for t in (33.0, 34.0)]), True, place.conf)
    assert c.segs == [[30.0, 40.0]]


def test_never_cuts_from_the_damaged_part(damaged, place):
    r, kills = place.examine(damaged)
    (found, segs), = highlights.plan(r, True, place.conf)[0]
    assert segs[0][0] >= 4.0                                  # 第一杀前 4 秒有一部分是坏的，从好的地方开始
    assert highlights.do_one(damaged, True, place.job).state == "剪好"


def test_goes_around_a_damaged_stretch_in_the_middle(match, tmp_path, place):
    """坏的那段在两杀中间：两边各剪一段，坏画面不能进成品"""
    p = str(tmp_path / "Valorant 2026.01.03 jett 3k.mp4")
    shutil.copy(match, p)
    fake.damage(p, 10.4, since=9.2)
    r, kills = place.examine(p)
    assert r["start"] < .1 and len(r["damaged"]) == 1 and r["holes"] == []
    x, y = r["damaged"][0]
    assert 7.6 < x <= 9.2 and 10.4 <= y < 11.9
    segs = place.segments(r, kills[:3], damaged=[(x, y)])
    assert len(segs) == 2 and segs[0][1] <= x + .01 and segs[1][0] >= y - .01
    done = highlights.do_one(p, True, place.job)
    assert (done.state, done.kills) == ("剪好", 3), done.note


def test_kills_inside_a_damaged_stretch_are_left_out():
    segs = cutter.segments([([10.0, 20.0, 40.0], False)], KEYS, 80.0, {}, [(18.0, 22.0)])
    assert segs == [[4.0, 15.5], [34.0, 46.0]]
    assert cutter.segments([([20.0], False)], KEYS, 80.0, {}, [(18.0, 22.0)]) == []


@pytest.mark.parametrize("error", [RuntimeError("花屏"), subprocess.TimeoutExpired("ffmpeg", 1), KeyboardInterrupt()])
def test_a_clip_gets_its_name_only_after_the_check(match, place, monkeypatch, error):
    """没检查完就停了，不能留下一个下次会被当成剪好了的"""
    seen = []

    def check(clip, *args):
        seen.append((os.path.dirname(clip), os.listdir(place.out)))
        raise error
    monkeypatch.setattr(highlights, "check", check)
    with pytest.raises(type(error)):
        highlights.do_one(match, True, place.job)
    assert seen == [(place.work, ["_check"])]                  # 检查的时候它还在临时文件夹里
    assert os.listdir(place.out) == ["_check"] and os.listdir(place.work) == []


def test_a_broken_clip_is_not_accepted(damaged):
    info = reader.probe(damaged)
    with pytest.raises(RuntimeError, match="成品检查没通过"):
        highlights.check(damaged, damaged, info, [[0.0, info["dur"]]])


def test_refuses_nonsense_cut_points(match, place):
    keys, dst = np.array([0.0, 1.0, 2.0]), os.path.join(place.out, "x.mp4")
    with pytest.raises(RuntimeError, match="剪切点不对"):
        cutter.cut(match, [[2.0, 1.0]], dst, keys, keys, place.work)
    assert os.listdir(place.work) == [] and not os.path.exists(dst)


def test_temporary_files_stay_out_of_the_synced_folder(place):
    assert not os.path.abspath(place.work).startswith(os.path.abspath(place.base) + os.sep)
    assert os.stat(place.work).st_dev == os.stat(place.out).st_dev
    open(os.path.join(place.work, "old.part"), "w").close()
    os.makedirs(os.path.join(place.work, "0123456789abcdef" * 2, "x"))
    files.workdir(place.base, place.out)
    assert os.listdir(place.work) == []                       # 上次中途关掉留下的，清掉


def test_temporary_files_when_the_clips_go_to_another_drive(place, monkeypatch):
    """用完整个删掉的文件夹：不能正好是谁自己建的"""
    real, mine = os.stat, os.path.join(place.out, "_tmp")
    os.makedirs(mine)
    with monkeypatch.context() as m:
        m.setattr(files.os, "stat", lambda p, **kw: SimpleNamespace(st_mode=real(p, **kw).st_mode, st_dev=str(p).startswith(place.out)))
        work = files.workdir(place.base, place.out)
    assert os.path.dirname(work) == place.out and work != mine and os.path.isdir(work)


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
