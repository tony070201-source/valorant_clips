# -*- coding: utf-8 -*-
"""听有没有人正在说话。声音是现做的：有音高的一段一段算说话，枪声和沙沙声不算。"""
import numpy as np
import pytest

import fake
from clipper import cutter, highlights, scan, voice


def heard(said, shots=(), seconds=8):
    return voice.stretches(voice.voiced(fake.speech(seconds, said, shots)), 0.0)


def test_hears_when_somebody_talks():
    got = heard([(1.0, 2.5), (4.0, 5.2)], shots=[.4, 3.0, 6.0])
    assert len(got) == 2 and np.allclose(got, [(1.0, 2.5 + voice.TAIL), (4.0, 5.2 + voice.TAIL)], atol=.12)


def test_a_short_pause_is_not_the_end():
    assert len(heard([(1.0, 2.0), (2.15, 3.0)])) == 1 and len(heard([(1.0, 2.0), (2.6, 3.5)])) == 2


@pytest.mark.parametrize("shots", [[], [1.0, 1.2, 1.4, 3.0]])
def test_shots_and_silence_are_not_talking(shots):
    assert heard([], shots) == [] and voice.stretches(voice.voiced(np.zeros(32000, "<i2")), 0.0) == []


def test_what_cannot_be_heard_is_not_talking():
    """轻得听不见的，或者别的声音比它响得多的，不算"""
    said = fake.speech(8, [(1.0, 2.5)])
    assert not voice.voiced((said * .0005).astype("<i2")).any()
    loud = np.clip(said * .01 + fake.speech(8, [(4.0, 6.0)]), -32768, 32767).astype("<i2")
    assert np.allclose(voice.stretches(voice.voiced(loud), 0.0), [(4.0, 6.0 + voice.TAIL)], atol=.12)


def test_listens_around_every_kill(tmp_path):
    """只要击杀以后的，时间是录像里的时间；没有声音的录像也不会出错"""
    raw, wav, mute = (str(tmp_path / n) for n in ("a.raw", "a.wav", "a.mp4"))
    fake.speech(40, [(3.0, 4.0), (21.0, 23.0), (30.5, 34.0)]).tofile(raw)
    fake._ff(["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", raw, wav])
    (a, b), = voice.talking(wav, [20.0])
    assert abs(a - 21.0) < .12 and abs(b - 23.0 - voice.TAIL) < .12
    (a, b), = voice.talking(wav, [2.0])                       # 录像刚开头就有一杀
    assert abs(a - 3.0) < .12 and abs(b - 4.0 - voice.TAIL) < .12
    assert voice.talking(wav, [5.0]) == [] and voice.talking(wav, []) == []
    fake._ff(["-i", wav, "-c:a", "aac", "-b:a", "128k", "-output_ts_offset", "5", mute])     # 不是从 0 秒开始的录像
    (a, b), = voice.talking(mute, [25.0])
    assert abs(a - 26.0) < .12 and abs(b - 28.0 - voice.TAIL) < .12
    fake._ff(["-f", "lavfi", "-t", "3", "-i", "testsrc=s=320x180:r=10", mute])
    assert voice.talking(mute, [1.0]) == []


def test_how_loud_it_is(tmp_path):
    """每 0.1 秒一格，和录像自己响的时候比，录得轻一点也一样；没有声音的录像是空的"""
    raw, wav, mute, late = (str(tmp_path / n) for n in ("a.raw", "a.wav", "a.mp4", "b.mp4"))
    said = fake.speech(70, [(3.0, 5.0), (62.0, 65.0)], shots=[20.0])
    for quieter in (1, 8, 60):
        (said // quieter).tofile(raw)
        fake._ff(["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", raw, wav])
        got = voice.loudness(wav)
        assert len(got) == 700 and all(isinstance(x, int) for x in got)
        assert np.median(got[31:49]) > -12 and np.median(got[621:649]) > -12 and got[200] > 0
        assert max(got[52:199] + got[220:619] + got[652:]) < -16
    hum = np.sin(np.arange(len(said)) * 2 * np.pi * 60 / 16000) * 9000 * (np.arange(len(said)) > 30 * 16000)
    (said // 2 + hum).astype("<i2").tofile(raw)                                # 低低的嗡嗡声不算
    fake._ff(["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", raw, wav])
    assert max(voice.loudness(wav)[310:610]) < -16
    picture = ["-f", "lavfi", "-t", "3", "-i", "testsrc=s=320x180:r=10"]
    fake._ff(picture + [mute])
    assert voice.loudness(mute) == []
    fake._ff(picture + ["-itsoffset", "1.5", "-f", "lavfi", "-t", "1", "-i", "sine=f=1000", "-map", "0:v", "-map", "1:a", late])
    got = voice.loudness(late)                                                 # 声音比画面晚开始的，也对得上
    assert max(got[:14]) < -20 and min(got[16:24]) > -3
    fake._ff(["-i", late, "-c", "copy", "-output_ts_offset", "5", mute])       # 不是从 0 秒开始的录像，时间和画面的一样算
    got = voice.loudness(mute)
    assert max(got[:64]) < -20 and min(got[66:74]) > -3


def test_a_recording_with_hardly_any_sound(tmp_path):
    """有声音那一轨，可是整个是静的，或者只响了一下：静的时候就是静的"""
    p, picture = str(tmp_path / "a.mp4"), ["-f", "lavfi", "-t", "30", "-i", "testsrc=s=320x180:r=10"]
    fake._ff(picture + ["-f", "lavfi", "-t", "30", "-i", "anullsrc=r=48000", p])
    assert len(voice.loudness(p)) >= 299 and max(voice.loudness(p)) < cutter.QUIET - 5
    fake._ff(picture + ["-f", "lavfi", "-t", "30", "-i", "sine=f=1000", "-af", "volume='between(t,10,11)':eval=frame", p])
    got = voice.loudness(p)
    assert min(got[101:109]) > 0 and max(got[:98] + got[112:]) < cutter.QUIET - 5


def test_waits_until_it_is_calm(tmp_path, place):
    """第 8 秒打死一个，队友从 9 秒说到 11.6 秒；第 38 秒又打死一个，之前 35.5 秒放了一个技能。
    本来停在 9.9 秒、35.9 秒接上，等说完了才停、放技能以前就接上"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.07 jett 2k.mp4"), 46, [8.0, 38.0], shots=[7.875, 37.875],
                       said=[(9.0, 11.6)], cast=[(2, 35.5)])
    r, _ = scan.load(p, place.store, place.work)
    (a, b), = r["cast"]
    assert abs(a - 34.75) < .3 and abs(b - 37) < .3 and len(r["loud"]) >= 459
    assert [round(x) for x, _ in r["fired"]] == [8, 8, 38, 38]                 # 一秒四张里看到的，和每秒 60 张里看到的
    (clip,), _, _, _ = highlights.plan(r, True, place.conf)
    (_, stop), (go, _) = clip.segs
    assert 11.6 < stop <= 12.3 and 34 <= go <= a
    (clip,), _, _, _ = highlights.plan(dict(r, loud=[], cast=[]), True, place.conf)
    (_, stop), (go, _) = clip.segs
    assert abs(stop - 9.9) < .3 and abs(go - 35.9) < .3
    (clip,), _, _, _ = highlights.plan(dict(r, loud=[], cast=[], reloads=[[9.0, 11.5]]), True, place.conf)
    assert abs(clip.segs[0][1] - 11.6) < .3                                    # 正在换弹
    for name, end in ("knife", 12.0), ("overdrive", 12.0), ("tour de force", 9.9):      # 飞刀拿出来又收起来了，没打死人
        (clip,), _, _, _ = highlights.plan(dict(r, loud=[], cast=[], held=[[name, 9.5, 11.0]]), True, place.conf)
        assert abs(clip.segs[0][1] - end) < .3


def test_a_clip_of_one_kill_waits_for_the_sentence(tmp_path, place):
    """第 6 秒一枪爆头，队友从第 7 秒说到 10.3 秒：平时停在 9 秒，等他说完"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.06 - 10.00.00.01.mp4"), 16, [6.0], gun="sheriff",
                       headshot=True, shots=[5.875], said=[(7.0, 10.3)])
    r, _ = scan.load(p, place.store, place.work)
    (clip,), _, _, _ = highlights.plan(r, False, place.conf)
    (a, b), = clip.segs
    assert abs(a - 3) < .3 and 10.4 < b < 10.9
    (clip,), _, _, _ = highlights.plan(dict(r, talk=[]), False, place.conf)
    assert clip.segs[0][0] == a and 9 <= clip.segs[0][1] < 9.3 and cutter.TIMING["short_after"] == 3
