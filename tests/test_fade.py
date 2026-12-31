# -*- coding: utf-8 -*-
"""接口处声音渐弱：只有那半秒多的声音变了，别的一个字节都不动。声音是现做的。"""
import os
import subprocess

import numpy as np
import pytest

import fake
from clipper import cutter, fade, ffmpeg, highlights, reader, scan

RATE = 48000


def clip(path, seconds=6, sounds=1, rate=RATE, channels=2, codec=("aac", "-b:a", "160k", "-aac_pns", "0"), first=0, silent=(), late=0,
         over=99):
    """一个小成品：画面是测试图，每条声音是沙沙声加几个音，一直一样响。从第 first 秒开始；silent 是哪几条没有声音；
    前 late 秒、第 over 秒以后都没有声音"""
    t = np.arange(seconds * rate) / rate
    args = ["-f", "lavfi", "-t", str(seconds), "-i", "testsrc=s=320x180:r=30"]
    for i in range(sounds):
        x = np.random.default_rng(i).normal(0, .05, len(t)) + sum(np.sin(2 * np.pi * f * (i + 1) * t) for f in (220, 610, 1770)) * .1
        np.repeat(x * (i not in silent) * (t >= late) * (t < over), channels).astype("<f4").tofile(path + ".%d.raw" % i)
        args += ["-f", "f32le", "-ar", str(rate), "-ac", str(channels), "-i", path + ".%d.raw" % i]
    maps = [x for i in range(sounds + 1) for x in ("-map", str(i))]
    fake._ff(args + maps + ["-c:v", "libx264", "-preset", "ultrafast", "-g", "15", "-c:a", *codec, "-output_ts_offset", str(first), "-f", "mp4", path])
    return path


def sound(path, track=0):
    """解出来的声音，(多少个采样, 几个声道)"""
    p = subprocess.run([ffmpeg.exe(), "-v", "error", "-i", path, "-map", "0:a:%d" % track, "-f", "f32le", "-"], capture_output=True)
    assert p.returncode == 0 and not p.stderr, p.stderr[-300:]
    return np.frombuffer(p.stdout, "<f4")


def loud(x, at, rate, channels):
    x = x[int((at - .02) * rate) * channels:int((at + .02) * rate) * channels]
    return np.sqrt(np.square(x).mean())


def listed(path, which):
    return [x[1:] for x in reader.packets(path, [], which=which)]


def content(path):
    with open(path, "rb") as f:
        return f.read()


@pytest.mark.parametrize("sounds, rate, channels, first", [(1, 48000, 2, 0), (2, 48000, 2, 0), (1, 44100, 1, 0), (1, 48000, 2, .3)])
def test_the_sound_goes_down_and_comes_back(tmp_path, sounds, rate, channels, first):
    """第 3 秒是接口：0.4 秒弱到没有，0.25 秒再起来，再远一点的地方和原来一样。有两条声音的两条都弱。
    成品不是从 0 秒开始的，从开头那一刻算起"""
    p = clip(str(tmp_path / "a.mp4"), sounds=sounds, rate=rate, channels=channels, first=first)
    assert abs(reader.begins(p) - first) < .01
    before = [sound(p, i) for i in range(sounds)]
    data, places = content(p), [listed(p, w) for w in ["v:0"] + ["a:%d" % i for i in range(sounds)]]
    packets = [fade.packets(p, i) for i in range(sounds)]
    assert fade.soften(p, 3.0, .4)
    early = 1024 / rate if first else 0                       # 不从 0 开始的，编码器垫在最前面的那一包也解出来了
    for i in range(sounds):
        after = sound(p, i)
        assert len(after) == len(before[i])
        for at, want in (2.5, 1), (2.7, .75), (2.8, .5), (2.9, .25), (3.01, 0), (3.12, .4), (3.2, .72), (3.4, 1):
            assert abs(loud(after, at + early, rate, channels) / loud(before[i], at + early, rate, channels) - want) < .1, at
        assert np.array_equal(after[:int(2.5 * rate) * channels], before[i][:int(2.5 * rate) * channels])
        assert np.array_equal(after[int(3.4 * rate) * channels:], before[i][int(3.4 * rate) * channels:])
        changed = [n for n, (x, y) in enumerate(zip(packets[i], fade.packets(p, i))) if x != y]
        assert changed == list(range(changed[0], changed[-1] + 1)) and len(changed) < .75 * rate / 1024
    now = content(p)
    assert len(now) == len(data) and places == [listed(p, w) for w in ["v:0"] + ["a:%d" % i for i in range(sounds)]]
    moved = np.flatnonzero(np.frombuffer(now, np.uint8) != np.frombuffer(data, np.uint8))
    assert len(moved) <= sum(len(x) - 7 for i in range(sounds) for x in packets[i][int(2.5 * rate / 1024):int(3.4 * rate / 1024)])
    picture = [subprocess.run([ffmpeg.exe(), "-v", "error", "-i", "-", "-map", "0:v", "-f", "framemd5", "-"], input=x, capture_output=True).stdout
               for x in (data, now)]
    assert picture[0] == picture[1]


@pytest.mark.parametrize("sounds, rate, channels, first", [(1, 48000, 2, 0), (2, 44100, 1, .3)])
def test_the_sound_goes_down_at_the_very_end(tmp_path, sounds, rate, channels, first):
    """整个成品的结尾：最后 0.4 秒弱到没有，再前面和原来一样。长度、画面、每一包的时间都不变"""
    p = clip(str(tmp_path / "a.mp4"), sounds=sounds, rate=rate, channels=channels, first=first)
    before, places, data = [sound(p, i) for i in range(sounds)], [listed(p, w) for w in ("v:0", "a:0")], content(p)
    assert fade.soften(p, 6.0, .4)
    early = 1024 / rate if first else 0
    for i in range(sounds):
        after = sound(p, i)
        assert len(after) == len(before[i])
        for at, want in (5.5, 1), (5.7, .75), (5.8, .5), (5.9, .25), (5.96, .1):
            assert abs(loud(after, at + early, rate, channels) / loud(before[i], at + early, rate, channels) - want) < .1, at
        assert np.array_equal(after[:int(5.5 * rate) * channels], before[i][:int(5.5 * rate) * channels])
        assert np.abs(after[-int(.01 * rate) * channels:]).max() < .03 * np.abs(before[i]).max()
    assert places == [listed(p, w) for w in ("v:0", "a:0")] and len(content(p)) == len(data)


@pytest.mark.parametrize("at, over", [(5.95, 99), (6.0, 5.9)])
def test_the_last_packets_of_a_clip(tmp_path, at, over):
    """声音比画面长一点点的，弱下去以后不会又响起来；最后几包本来就没有声音的，也能渐弱"""
    p = clip(str(tmp_path / "a.mp4"), over=over)
    before = sound(p)
    assert fade.soften(p, at, .4)
    after = sound(p)
    assert abs(loud(after, at - .2, RATE, 2) / loud(before, at - .2, RATE, 2) - .5) < .1
    assert np.abs(after[int(at * RATE) * 2:]).max(initial=0) < .03 * np.abs(before).max()


def test_padding_is_skipped_when_playing(tmp_path):
    """补到一样长的，听起来和没补的一样"""
    some = fade.packets(clip(str(tmp_path / "a.mp4"), 2), 0)[:20]
    plain = fade.decode(some, 2)
    for more in (0, 1, 2, 3, 16, 17, 18, 40, 269, 270, 271, 272, 700):
        filled = []
        for x in some:
            long = len(x) + more
            head = x[:3] + bytes([x[3] & 252 | long >> 11, long >> 3 & 255, (long & 7) << 5 | x[5] & 31, x[6]])
            filled.append(head + fade.fill(x[7:], long - 7))
        assert [len(x) for x in filled] == [len(x) + more for x in some]
        assert np.array_equal(fade.decode(filled, 2), plain), more


def test_what_cannot_be_done_stays_as_it_is(tmp_path, monkeypatch):
    """太靠近开头、不是 AAC、没有声音、接口前面是静的、八个声道、码率降不下来、写出来不对、不知道是哪一包的：一个字节都不变"""
    p = clip(str(tmp_path / "a.mp4"))
    data = content(p)
    assert not fade.soften(p, .2, .4) and content(p) == data
    monkeypatch.setattr(fade, "KBPS", (512,))
    assert not fade.soften(p, 3.0, .4) and content(p) == data
    monkeypatch.undo()
    monkeypatch.setattr(fade, "CLOSE", 0)
    assert not fade.soften(p, 3.0, .4) and content(p) == data
    monkeypatch.undo()
    every = reader.packets
    monkeypatch.setattr(reader, "packets", lambda *a, **b: every(*a, **b)[1:])
    assert not fade.soften(p, 3.0, .4) and content(p) == data
    monkeypatch.undo()
    for name, how in ("b.mp4", dict(codec=("libmp3lame",))), ("c.mp4", dict(sounds=0)), ("d.mp4", dict(late=2.8)), ("e.mp4", dict(channels=8)):
        q = clip(str(tmp_path / name), **how)
        data = content(q)
        assert not fade.soften(q, 3.0, .5) and content(q) == data, name
    assert fade.soften(p, 3.0, .4)


@pytest.mark.parametrize("mute", [0, 1])
def test_a_silent_track_needs_no_fade(tmp_path, mute):
    """游戏和麦克风分开录、麦克风静音的：有声音的那条渐弱就算做成了，静音的那条不动。有声音的做不成，还是没做成"""
    p = clip(str(tmp_path / "a.mp4"), sounds=2, silent=(mute,))
    before = [fade.packets(p, i) for i in (0, 1)]
    assert not fade.soften(p, .2, .4) and [fade.packets(p, i) for i in (0, 1)] == before
    assert fade.soften(p, 3.0, .4)
    after = [fade.packets(p, i) for i in (0, 1)]
    assert after[mute] == before[mute] and after[1 - mute] != before[1 - mute]


def test_which_joints_are_loud():
    """两边随便哪边很响都算；最后一个是整个成品的结尾，只看停下来的那一边"""
    segs, quiet = [[10.0, 20.0], [40.0, 45.5], [80.0, 90.0]], [-30] * 1000
    assert cutter.noisy(segs, quiet) == cutter.noisy(segs, []) == []
    for i, want in [(197, [10.0]), (199, [10.0]), (200, []), (196, []), (400, [10.0]), (402, [10.0]), (403, []), (399, []), (454, [15.5]), (800, [15.5]),
                    (897, [25.5]), (899, [25.5]), (896, []), (900, []), (99, [])]:
        assert cutter.noisy(segs, quiet[:i] + [cutter.LOUD + 1] + quiet[i + 1:]) == want, i
        assert cutter.noisy(segs, quiet[:i] + [cutter.LOUD] + quiet[i + 1:]) == []
    assert cutter.noisy(segs, [0] * 1000) == [10.0, 15.5, 25.5] and cutter.noisy([[0.0, 99.0]], [0] * 1000) == [99.0]


@pytest.mark.parametrize("down", [.4, 0])
def test_a_joint_where_it_never_gets_calm(tmp_path, place, down):
    """两杀中间一直有人在说话：接口的声音渐弱，别的都是原片里的；不要渐弱的，整条声音都是原片里的"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.07 jett 2k.mp4"), 38, [8.0, 30.0], said=[(2.0, 35.0)])
    r, _ = scan.load(p, place.store, place.work)
    place.conf["timing"] = dict(fade=down, calm=0)
    (one,), _, _, _ = highlights.plan(r, True, place.conf)
    (a, b), _ = one.segs
    assert cutter.noisy(one.segs, r["loud"]) == [b - a]
    done = highlights.do_one(p, True, place.job)
    assert done.state == "剪好" and "渐弱" not in done.note
    made = os.path.join(place.out, highlights.finished(r["name"], place.out)[0])
    theirs = {x[7:] for x in fade.packets(p, 0)}
    other = [t for (_, t, _), x in zip(listed(made, "a:0"), fade.packets(made, 0)) if x[7:] not in theirs]
    if not down:
        assert other == []
        return
    assert 10 < len(other) < 18 and b - a - .6 < other[0] and other[-1] < b - a + .4        # 现画的录像，一包有 0.064 秒
    x = sound(made)
    assert loud(x, b - a + .03, 16000, 1) < .05 * np.sqrt(np.square(x).mean())


def test_nothing_is_touched_when_no_fade_is_wanted(monkeypatch):
    """不要渐弱的，根本不去碰声音：不是 AAC 的录像才不会说没能渐弱"""
    asked = []
    monkeypatch.setattr(fade, "soften", lambda *a: asked.append(a))
    monkeypatch.setattr(highlights, "check", lambda *a: None)
    r, segs = {"loud": [0.0] * 100, "info": {}}, [[1.0, 3.0], [5.0, 8.0]]
    assert highlights.polish("a", "", r, segs, 0) == 0 and asked == []
    assert highlights.polish("a", "", r, segs, .3) == 2 and asked == [("a", 2.0, .3), ("a", 5.0, .3)]


def test_says_so_when_it_could_not_be_faded(tmp_path, place, monkeypatch):
    p = fake.recording(str(tmp_path / "Valorant 2026.01.07 jett 2k.mp4"), 38, [8.0, 30.0], said=[(2.0, 37.0)])
    place.conf["timing"] = dict(calm=0)
    monkeypatch.setattr(fade, "KBPS", ())
    assert highlights.do_one(p, True, place.job).note.endswith("；声音没能渐弱")


def test_a_clip_that_stops_while_it_is_loud(tmp_path, place):
    """说个不停的，等了 5 秒也说不完，还是要停：声音在最后弱下去，别的都是原片里的"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.07 jett 2k.mp4"), 30, [8.0, 9.0], said=[(2.0, 29.0)])
    r, _ = scan.load(p, place.store, place.work)
    (one,), _, _, _ = highlights.plan(r, True, place.conf)
    (a, b), = one.segs
    last = max(k.time for s in one.found for k in s.kills)
    assert 6 <= b - last <= 11 and cutter.noisy(one.segs, r["loud"]) == [b - a]
    done = highlights.do_one(p, True, place.job)
    assert done.state == "剪好" and "渐弱" not in done.note
    made = os.path.join(place.out, highlights.finished(r["name"], place.out)[0])
    theirs = {x[7:] for x in fade.packets(p, 0)}
    other = [t for (_, t, _), x in zip(listed(made, "a:0"), fade.packets(made, 0)) if x[7:] not in theirs]
    assert 5 < len(other) < 12 and b - a - .6 < other[0]
    x = sound(made)
    assert np.sqrt(np.square(x[-800:]).mean()) < .1 * np.sqrt(np.square(x).mean())
