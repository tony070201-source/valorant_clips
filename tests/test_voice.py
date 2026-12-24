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
    fake._ff(["-f", "lavfi", "-t", "3", "-i", "testsrc=s=320x180:r=10", mute])
    assert voice.talking(mute, [1.0]) == []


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
