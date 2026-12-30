# -*- coding: utf-8 -*-
"""读录像：好的、坏的、缺关键帧的、解码器中途停下的，都要读全或者说清楚哪里没读到。"""
import shutil

import numpy as np
import pytest

import fake
from clipper import reader

EXPECT = [6.0, 7.5, 12.0, 26.0, 28.0]


def read(path):
    info, seen = reader.probe(path), []
    res = reader.read(path, info, reader.SCAN, lambda t, img: seen.append(t))
    return info, res, sorted(seen)


def close(got, want):
    assert len(got) == len(want), got
    assert max(abs(a - b) for a, b in zip(got, want)) <= .3, got


def test_healthy_recording_is_read_completely(match):
    info, res, seen = read(match)
    assert res.start < .1 and res.holes == []
    assert len(res.keys) == 144                       # 36 秒，每 0.25 秒一个关键帧
    assert np.diff(seen).max() < .3
    assert len(res.steps) == 1                        # 一次就读完，没有走弯路


def test_damaged_start_is_skipped_and_the_rest_is_read(damaged, place):
    info, res, seen = read(damaged)
    assert 4.0 <= res.start <= 5.3
    assert res.holes == [] and min(res.keys) >= res.start
    r, kills = place.examine(damaged)
    close(kills, EXPECT)
    close(r["changes"], [15.0])


def test_readable_islands_inside_the_damage_are_not_trusted(match, tmp_path):
    """坏掉的那段里偶尔解得出来的画面，其实是很久以后的，不能当真"""
    p = str(tmp_path / "Valorant 2026.01.04 jett 3k.mp4")
    shutil.copy(match, p)
    fake.damage(p, 3.0)
    fake.damage(p, 9.0, since=7.0)                    # 4 到 6 秒是好的，但夹在中间
    _, res, seen = read(p)
    assert 9.0 <= res.start <= 10.3 and min(seen) >= res.start - .01
    assert res.damaged == []


def test_continues_after_the_decoder_gives_up(match, monkeypatch):
    """旧版的毛病：解码器中途停下，只解出几张也当作成功，后面整段都丢了"""
    real, calls = reader.decode, []

    def flaky(path, info, sheet, way, a, b, dense, on_frame):
        calls.append(a)
        if len(calls) <= 2:                           # 前两次都只解 2 秒就停
            b = min(b, a + 2)
        return real(path, info, sheet, way, a, b, dense, on_frame)
    monkeypatch.setattr(reader, "decode", flaky)
    _, res, seen = read(match)
    assert res.holes == [] and np.diff(seen).max() < .3
    assert 3 <= len(calls) <= 5


def test_falls_back_when_one_way_of_decoding_yields_nothing(match, monkeypatch):
    monkeypatch.setattr(reader, "ways", lambda info, dense: [["-hwaccel", "nothing"], reader.CPU])
    _, res, _ = read(match)
    assert res.holes == [] and len(res.keys) == 144
    assert [s["new"] for s in res.steps] == [0, 144]


def test_reports_what_could_not_be_read(match, monkeypatch):
    """怎么都解不出来的一段要老实说出来，不能装作读完了"""
    real = reader.decode

    def blind(path, info, sheet, way, a, b, dense, on_frame):
        def skip(t, img):
            if not 9.9 < t < 14.1:
                on_frame(t, img)
        return real(path, info, sheet, way, a, b, dense, skip)
    monkeypatch.setattr(reader, "decode", blind)
    _, res, _ = read(match)
    assert len(res.holes) == 1
    assert res.holes[0][0] <= 10 and res.holes[0][1] >= 14


def test_a_gap_that_begins_at_an_odd_time(tmp_path, monkeypatch):
    """5.625 秒以后有几个关键帧解不出来。补的时候只取得到 0.25 的整数倍那些时间的图，不能从 5.625 数起"""
    p, real = fake.recording(str(tmp_path / "Valorant 2026.02.03 odd 1k.mp4"), 10, [3.0], gop=5 / 16), reader.decode
    monkeypatch.setattr(reader, "decode", lambda path, info, sheet, way, a, b, dense, on_frame: real(
        path, info, sheet, way, a, b, dense, lambda t, img: (dense or not 5.7 < t < 6.8) and on_frame(t, img)))
    _, res, seen = read(p)
    assert 5.625 in res.keys and res.holes == [] and np.diff(seen).max() <= reader.MAX_GAP


def test_few_keyframes(tmp_path, place):
    """十秒才有一个关键帧：中间要完整解码补上"""
    p = fake.recording(str(tmp_path / "Valorant 2026.02.01 sparse 2k.mp4"), 20, [5.0, 11.0], gop=10)
    info, res, seen = read(p)
    assert len(res.keys) == 2 and res.holes == []
    assert np.diff(seen).max() <= reader.MAX_GAP
    close(place.examine(p)[1], [5.0, 11.0])


def test_av1(tmp_path, place):
    try:
        p = fake.recording(str(tmp_path / "Valorant 2026.02.02 av1 1k.mp4"), 10, [5.0], codec="libsvtav1")
    except AssertionError as e:
        pytest.skip("这个 ffmpeg 不能生成 AV1：%s" % e)
    info, res, _ = read(p)
    assert info["codec"] == "av1" and res.holes == []
    close(place.examine(p)[1], [5.0])


def test_broken_pictures():
    rng = np.random.default_rng(0)
    good = np.kron(rng.integers(30, 200, (20, 36, 3)), np.ones((10, 10, 1))).astype(np.uint8)
    assert not reader.broken(good)
    assert reader.broken(np.repeat(good[:1], 200, 0))                       # 整列拖成竖条
    assert reader.broken(np.full((200, 360, 3), 128, np.uint8))             # 一片死灰
    assert not reader.broken(np.full((200, 360, 3), 235, np.uint8))         # 被闪白不算坏
    green = good.copy()
    green[80:] = (4, 210, 6)
    assert reader.broken(green)                                             # 下半截纯绿
