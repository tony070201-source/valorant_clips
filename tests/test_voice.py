# -*- coding: utf-8 -*-
"""听有没有人正在说话。声音是现做的：有音高的一段一段算说话，枪声和沙沙声不算。"""
import numpy as np
import pytest

import fake
from clipper import cutter, highlights, scan, voice


def heard(said, shots=(), seconds=8):
    return voice.stretches(voice.voiced(fake.speech(seconds, said, shots)))


def close(got, said):
    """听出来的几句：开头对得上，结尾多留了一点"""
    return len(got) == len(said) and all(abs(a - x) < .12 and abs(b - y - voice.TAIL) < .12 for (a, b), (x, y) in zip(got, said))


def test_hears_when_somebody_talks():
    said = [(1.0, 2.5), (4.0, 5.2)]
    assert close(heard(said, shots=[.4, 3.0, 6.0]), said)
    assert close(heard(said, shots=[1.5, 4.4]), said)                          # 说话的时候有人开枪


def test_a_short_pause_is_not_the_end():
    assert close(heard([(1.0, 2.0), (2.35, 3.0)]), [(1.0, 3.0)]) and len(heard([(1.0, 2.0), (2.75, 3.5)])) == 2
    assert heard([(1.0, 1.08), (3.0, 3.08)]) == []                             # 短短一声，不是在说话


def lines(*said, starts=()):
    """直接告诉它哪几段听得到人声，不用真的声音"""
    on = np.zeros(1600, bool)
    for a, b in said:
        on[int(round(a * 40)):int(round(b * 40))] = True
    return voice.stretches(on, starts)


@pytest.mark.parametrize("said, start, want", [
    ([(5, 9), (9.3, 11)], 9.0, [(5, 9.2), (9.3, 11.2)]),                      # 队友说完了，新回合一开始游戏自己来一句台词
    ([(5, 8.625), (8.8, 10)], 9.0, [(5, 8.8), (8.8, 10.2)]),                  # 台词紧跟着的：结尾多留的那一点，不会听到台词的开头
    ([(5, 9), (9.3, 11)], 20.0, [(5, 11.2)]), ([(5, 9), (9.3, 11)], None, [(5, 11.2)]),     # 不是新回合的时候，停得很短就是同一句
    ([(5, 9), (9.3, 12)], 9.0, [(5, 12.2)]),                                  # 一直说下去的还是队友
    ([(5, 8.4), (8.6, 10)], 9.0, [(5, 10.2)]), ([(5, 9.9), (10.2, 11)], 9.0, [(5, 11.2)]),  # 开口的时候不对，不是台词
    ([(5, 9.2), (9.3, 11)], 9.0, [(5, 11.2)]),                                # 没停下来换气
    ([(9.3, 11)], 9.0, [(9.3, 11.2)]),
])
def test_the_first_words_of_a_new_round_are_the_game(said, start, want):
    assert lines(*said, starts=[start] if start else []) == [list(map(float, x)) for x in want]


@pytest.mark.parametrize("shots", [[], [1.0, 1.2, 1.4, 3.0]])
def test_shots_and_silence_are_not_talking(shots):
    assert heard([], shots) == [] and voice.stretches(voice.voiced(np.zeros(32000, "<i2"))) == []
    assert len(voice.voiced(np.zeros(100, "<i2"))) == 0 and voice.stretches(voice.voiced(np.zeros(0, "<i2"))) == []


def test_other_sounds_with_a_pitch_are_not_talking():
    """嗡嗡声一直是一个调，滴答声只有一条线，隆隆声低低的一片"""
    t, rng = np.arange(8 * 16000) / 16000, np.random.default_rng(1)
    hum = sum(np.sin(2 * np.pi * 120 * k * t) for k in range(1, 9)) * 1500
    ticks = np.sin(2 * np.pi * 1000 * t) * (t % 1 < .15) * 8000
    rumble = np.convolve(rng.normal(0, 27000, len(t)), np.ones(80) / 80, "same")
    for x in (hum, ticks, rumble):
        assert voice.stretches(voice.voiced((x + rng.normal(0, 60, len(t))).astype("<i2"))) == []
    said = fake.speech(8, [(3.0, 5.0)]) * .5
    assert close(voice.stretches(voice.voiced((said + hum).astype("<i2"))), [(3.0, 5.0)])


def test_a_short_sentence_in_the_middle_of_silence():
    """前后都静，忽然很响的一小句，声音还是沙哑的：上上下下一起亮起来，那几条线也认得出"""
    t = np.arange(8 * 16000) / 16000
    said = fake.speech(8, [(3.0, 3.6)]).astype(float) - fake.speech(8, [])                         # 只有人声，没有一直都在的沙沙声
    said += np.random.default_rng(4).normal(0, 1, len(t)) * np.where((t >= 3) & (t < 3.6), 2500, 30)
    assert close(voice.stretches(voice.voiced(np.clip(said, -32768, 32767).astype("<i2"))), [(3.0, 3.6)])


def test_what_cannot_be_heard_is_not_talking():
    """轻得听不见的，或者别的声音比它响得多的（小声放着的音乐也有线），不算"""
    said = fake.speech(8, [(1.0, 2.5)])
    assert not voice.voiced((said * .0005).astype("<i2")).any()
    shots = fake.speech(8, [], shots=np.arange(3, 7.8, .3))
    assert voice.voiced((said * .3 + shots * .5).astype("<i2")).any() and not voice.voiced((said * .05 + shots * .5).astype("<i2")).any()
    loud = np.clip(said * .01 + fake.speech(8, [(4.0, 6.0)]), -32768, 32767).astype("<i2")
    assert close(voice.stretches(voice.voiced(loud)), [(4.0, 6.0)])


def test_listens_to_the_whole_recording(tmp_path):
    """时间是录像里的时间，一分钟一分钟听的，接起来也不会断；没有声音的录像也不会出错"""
    raw, wav, mute = (str(tmp_path / n) for n in ("a.raw", "a.wav", "a.mp4"))
    said = [(3.0, 4.0), (21.0, 23.0), (59.0, 61.0), (92.0, 94.0)]
    fake.speech(95, said).tofile(raw)
    fake._ff(["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", raw, wav])
    loud, talk = voice.listen(wav)
    assert close(talk, said) and len(loud) == 950
    fake._ff(["-i", wav, "-c:a", "aac", "-b:a", "128k", "-output_ts_offset", "5", mute])     # 不是从 0 秒开始的录像
    assert close(voice.listen(mute)[1], [(a + 5, b + 5) for a, b in said])
    fake._ff(["-f", "lavfi", "-t", "3", "-i", "testsrc=s=320x180:r=10", mute])
    assert voice.listen(mute) == ([], [])


def test_a_full_minute_makes_no_difference(tmp_path):
    """和一次从头听到尾一样：刚过整分钟就停了的嗡嗡声，不会当成有人说了一个字；最后剩下几秒，里面很轻的一句，和前面的枪声比才知道听不见"""
    raw, wav, t = str(tmp_path / "a.raw"), str(tmp_path / "a.wav"), np.arange(95 * 16000) / 16000
    said = [(20.0, 22.0), (65.0, 66.0)]
    hum = sum(np.sin(2 * np.pi * 110 * k * t) for k in range(1, 7)) * 900 * np.clip(np.minimum(t - 58, 60.4 - t) * 3, 0, 1)
    quiet = fake.speech(63, [(61.0, 62.0)]) * .05 + fake.speech(63, [(5.0, 9.0)], shots=np.arange(10, 59, .3)) * .8
    for sound, want in (fake.speech(95, said) + hum, said), (quiet, [(5.0, 9.0)]):
        np.clip(sound, -32768, 32767).astype("<i2").tofile(raw)
        fake._ff(["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", raw, wav])
        assert close(voice.listen(wav)[1], want)


def test_how_loud_it_is(tmp_path):
    """每 0.1 秒一格，和录像自己响的时候比，录得轻一点也一样；没有声音的录像是空的"""
    raw, wav, mute, late = (str(tmp_path / n) for n in ("a.raw", "a.wav", "a.mp4", "b.mp4"))
    said = fake.speech(70, [(3.0, 5.0), (62.0, 65.0)], shots=[20.0])
    for quieter in (1, 8, 60):
        (said // quieter).tofile(raw)
        fake._ff(["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", raw, wav])
        got = voice.listen(wav)[0]
        assert len(got) == 700 and all(isinstance(x, int) for x in got)
        assert np.median(got[31:49]) > -12 and np.median(got[621:649]) > -12 and got[200] > 0
        assert max(got[52:199] + got[220:619] + got[652:]) < -16
    hum = np.sin(np.arange(len(said)) * 2 * np.pi * 60 / 16000) * 9000 * (np.arange(len(said)) > 30 * 16000)
    (said // 2 + hum).astype("<i2").tofile(raw)                                # 低低的嗡嗡声不算
    fake._ff(["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", raw, wav])
    assert max(voice.listen(wav)[0][310:610]) < -16
    picture = ["-f", "lavfi", "-t", "3", "-i", "testsrc=s=320x180:r=10"]
    fake._ff(picture + [mute])
    assert voice.listen(mute)[0] == []
    fake._ff(picture + ["-itsoffset", "1.5", "-f", "lavfi", "-t", "1", "-i", "sine=f=1000", "-map", "0:v", "-map", "1:a", late])
    got = voice.listen(late)[0]                                                 # 声音比画面晚开始的，也对得上
    assert max(got[:14]) < -20 and min(got[16:24]) > -3
    fake._ff(["-i", late, "-c", "copy", "-output_ts_offset", "5", mute])       # 不是从 0 秒开始的录像，时间和画面的一样算
    got = voice.listen(mute)[0]
    assert max(got[:64]) < -20 and min(got[66:74]) > -3


def test_a_recording_with_hardly_any_sound(tmp_path):
    """有声音那一轨，可是整个是静的，或者只响了一下：静的时候就是静的"""
    p, picture = str(tmp_path / "a.mp4"), ["-f", "lavfi", "-t", "30", "-i", "testsrc=s=320x180:r=10"]
    fake._ff(picture + ["-f", "lavfi", "-t", "30", "-i", "anullsrc=r=48000", p])
    assert len(voice.listen(p)[0]) >= 299 and max(voice.listen(p)[0]) < cutter.QUIET - 5
    fake._ff(picture + ["-f", "lavfi", "-t", "30", "-i", "sine=f=1000", "-af", "volume='between(t,10,11)':eval=frame", p])
    got = voice.listen(p)[0]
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
    still = dict(r, loud=[], cast=[], talk=[])

    def joint(**more):
        (clip,), _, _, _ = highlights.plan(dict(still, **more), True, place.conf)
        return clip.segs[0][1], clip.segs[1][0]
    stop, go = joint()
    assert abs(stop - 9.9) < .3 and abs(go - 35.9) < .3
    assert abs(joint(reloads=[[9.0, 11.5]])[0] - 11.6) < .3                    # 正在换弹
    assert abs(joint(loud=[0 if 90 <= i < 120 else -40 for i in range(460)])[0] - 12.0) < .3       # 很响，不知道是什么声音
    for name, end in ("knife", 12.0), ("overdrive", 12.0), ("tour de force", 9.9):      # 飞刀拿出来又收起来了，没打死人
        assert abs(joint(held=[[name, 9.5, 11.0]])[0] - end) < .3
    (x, y), = r["talk"]                                                        # 说得很轻也一样：说完了才停，不从半句话接上
    assert 11.7 < y <= joint(talk=[[x, y]])[0] < y + .3 and 33.9 < joint(talk=[[34.3, 36.5]])[1] <= 34.3


def test_a_clip_of_one_kill_waits_for_the_sentence(tmp_path, place):
    """第 6 秒一枪爆头，队友从第 7 秒说到 10.3 秒：平时停在 9 秒，等他说完"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.06 - 10.00.00.01.mp4"), 16, [6.0], gun="sheriff",
                       headshot=True, shots=[5.875], said=[(7.0, 10.3)])
    r, _ = scan.load(p, place.store, place.work)
    (clip,), _, _, _ = highlights.plan(r, False, place.conf)
    (a, b), = clip.segs
    assert abs(a - 3) < .3 and 10.4 < b < 10.9
    (clip,), _, _, _ = highlights.plan(dict(r, talk=[], loud=[]), False, place.conf)
    assert clip.segs[0][0] == a and 9 <= clip.segs[0][1] < 9.3 and cutter.TIMING["short_after"] == 3
