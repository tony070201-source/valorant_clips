# -*- coding: utf-8 -*-
"""读计时器：一回合分出输赢以后，画面到什么时候为止还是这一回合的。"""
import numpy as np
import pytest

import fake
from clipper import clock, highlights, scan
from test_score import bar

rng = np.random.default_rng(5)


def shown(seconds, shift=(0, 0), noise=12.0, back=None):
    """比分那一块，360 x 44，正中间画上计时器"""
    a = bar(4, 7, noise=noise).astype(float)
    if back is not None:
        a[:] = back
    t = np.roll(fake.timer(seconds), shift, (0, 1))
    at = a[4:38, 135:225]
    at += (t[..., :3] - at) * t[..., 3:] / 255
    return np.clip(a, 0, 255).astype(np.uint8)


def test_reads_every_time():
    faces = [clock.strokes(shown(s, (int(rng.integers(-2, 3)), int(rng.integers(-1, 2))))) for s in range(100)]
    assert clock.read(faces).tolist() == list(range(100))


def test_says_nothing_when_there_is_no_time_to_read():
    """没有计时器、整个是杂色的、天太亮看不清的"""
    nothing = [bar(4, 7), rng.integers(0, 255, (44, 360, 3)).astype(np.uint8), np.zeros((44, 360, 3), np.uint8), shown(29, back=250)]
    assert clock.read([clock.strokes(a) for a in nothing]).tolist() == [-1] * 4


STEP = .25


def aftermath(ends, counts=(), jumps=(), hidden=(), still=(), points=7, theirs=3, seconds=80):
    """编一段：counts 是 [(从几秒起, 计时器从几往下数, 数几秒)]；jumps 是 {第几秒画面一下子变了: 变了多少}；
    hidden 是比分和计时器都看不见的几段，still 是画面不动的几段，别的时候都在动；points 比 theirs 是比分"""
    ts = np.arange(0, seconds, STEP)
    left, change, calm, seen = np.full(len(ts), -1), np.full(len(ts), 12.0), np.zeros(len(ts), bool), np.ones(len(ts), bool)
    for t, v, n in counts:
        on = (ts >= t) & (ts < t + n)
        left[on] = v - (ts[on] - t).astype(int)
    for a, b in hidden:
        left[(ts >= a) & (ts < b)], seen[(ts >= a) & (ts < b)] = -1, False
    for a, b in still:
        calm[(ts >= a) & (ts < b)] = True
    for t, much in dict(jumps).items():
        change[np.flatnonzero(ts < t)[-1]] = much
    return clock.aftermath(ts, list(ends), left, change, calm, np.where(seen, points, -1), np.where(seen, theirs, -1))


def play(*args, **more):
    """每一回合 [(什么时候分出输赢, 画面到第几秒为止还是这一回合的)]"""
    return aftermath(*args, **more)[0]


def test_until_the_next_round_begins():
    """20 秒分出输赢，26.75 秒回到出生点：留到那以前的最后一张。换边的时候从 0:44 数起"""
    for first in (29, 44):
        assert play([20.0], [(20.0, 6, 6), (26.8, first, 25)], {26.75: 90}) == [(20.0, 26.5)]
    assert play([20.0], [(28.0, 28, 25)], {26.75: 90, 24.0: 95}) == [(20.0, 26.5)]           # 过了一秒才看清计时器，画面早就换了
    for first in (28, 43):                                   # 画面换得不明显，只有计时器说得准
        assert play([20.0], [(28.8, first, 25)], {27.75: 24}) == [(20.0, 27.5)]
    for counts in [(26.8, 29, 25), (66.3, 29, 13)], [(66.3, 29, 13)]:                          # 有一次没看清计时器的，不会当成是下一次
        assert play([20.0, 60.0], counts, {26.75: 90, 66.25: 70}) == [(20.0, 26.5), (60.0, 66.0)]


def test_the_clock_must_be_counting():
    """像 0:29 的，停在那里不动、后面没接着往下数，或者是从 0:35 一路数下来的，都不是新的回合"""
    for counts in [(23.0, 29, 1)], [(23.0, 29, 2), (25.0, 12, 5)], [(23.5, 35, 20)]:
        assert play([20.0], counts, {23.0: 90}) == [(20.0, 26.5)]
    assert play([20.0], [(28.0, 28, .5)], {26.75: 40}) == [(20.0, 26.5)]                    # 只看清了一眼的，也不是这一回合还在数
    once = np.r_[np.full(40, -1), 29 - np.arange(100) // 4, np.full(100, -1)]
    swap = np.r_[np.full(40, -1), 44 - np.arange(20) // 4, np.full(40, -1), 29 - np.arange(100) // 4, np.full(40, -1)]          # 从 0:44 数到 0:29，中间没看清
    for left in once, swap:
        assert len(clock.begins(np.arange(0, 60, STEP), left, np.full(240, 5.0), np.zeros(240, bool))) == 1            # 一个回合只有一次


def test_he_comes_back_after_the_next_round_began():
    """切出去了，下一回合开始了两秒才切回来：切回来那一下变得更多，可是照计时器算，26.75 秒就开始了"""
    assert play([20.0], [(28.8, 27, 25)], {26.75: 40, 28.75: 90}) == [(20.0, 26.5)]
    assert play([20.0], [(27.3, 28, 25)], {26.75: 40}) == [(20.0, 26.5)]


def test_only_the_picture_can_be_seen():
    """计时器看不清，或者打完整场没有下一回合的：画面整个换掉那一下。太早的是自己转头，太晚的不等。什么都看不出来的当成 6.5 秒，
    录像马上就完了也一样"""
    assert play([20.0], jumps={28.25: 40}) == [(20.0, 28.0)]
    assert play([20.0], jumps={22.0: 99, 27.0: 30, 28.25: 40}) == [(20.0, 26.75)]
    assert play([20.0], jumps={25.5: 99}) == play([20.0], jumps={30.5: 99}) == play([20.0], jumps={27.0: 20}) == [(20.0, 26.5)]
    assert play([20.0], seconds=30) == play([20.0], seconds=29.5) == play([20.0], points=13) == [(20.0, 26.5)]


def test_the_recording_ends_before_the_next_round():
    """录像完的时候还在这一回合里：计时器还在数，或者打完了整场、正在放 VICTORY。剪的时候自然停在录像结尾"""
    assert play([20.0], [(20.0, 7, 9)], seconds=28) == play([20.0], [(20.0, 7, 7.75)], seconds=28) == [(20.0, 29.6)]
    assert play([20.0], seconds=29.5, points=13) == play([20.0], seconds=28, points=13) == [(20.0, 29.6)]
    for seconds in 28, 28.5, 29.5, 30:                       # 0:00 早就没了，画面也回到了出生点，只是换得不明显、看不清新的计时器
        assert play([20.0], [(20.0, 6, 7)], {26.75: 24}, seconds=seconds) == [(20.0, 26.5)]
    (_, until), = play([20.0], [(20.0, 7, 8)], seconds=29)    # 最后一次看见 0:00 是 27.75 秒
    assert abs(until - 27.4) < .1


def test_the_clock_of_this_round_is_still_counting():
    """画面闪了一下，可是计时器还在数这一回合剩下的几秒：还没换。回到出生点以后，0:00 会多停一张小图"""
    own = [(20.6, 6, 7)]                                     # 最后一次看见 0:00 是 27.5 秒
    assert play([20.0], own, {26.25: 99, 27.75: 40}) == [(20.0, 27.5)]
    assert play([20.0], own, {27.25: 40}) == [(20.0, 27.0)] and play([20.0], own, {27.0: 40}) == play([20.0], own)
    assert abs(play([20.0], own)[0][1] - 27.2) < .1          # 没看出来画面是什么时候换的


def test_a_number_seen_only_once_is_not_the_clock():
    """回到出生点以后有一张看错了，像是 0:05：这一回合还是早就完了。接着两张都是的，才是真的还没完"""
    for counts, until in ((), 26.5), ([(29.0, 5, .25)], 26.5), ([(29.0, 5, .5)], 28.9):
        assert abs(play([20.0], [(20.6, 6, 6), *counts], {26.75: 40})[0][1] - until) < .01


def test_a_recording_that_ends_soon_after_the_next_round_began():
    """来不及从 0:29 往下数了：有两张都是 0:29 就算"""
    def until(seconds, much=24, **kw):
        return play([70.0], kw.pop("counts", [(77.3, 29, 3)]), {77.25: much}, seconds=seconds, **kw)[0][1]
    assert until(77.9) == until(79.1) == until(77.6, 40) == 77.0
    assert until(77.6) == until(77.9, counts=[(74.1, 32, 9)]) == 76.5        # 只有一张；从 0:32 一路数下来的


@pytest.mark.parametrize("points, theirs, want", [(7, 5, 16.4), (12, 12, 16.4), (7, 4, 31.4), (13, 0, 31.4)])
@pytest.mark.parametrize("seen", [32.0, 33.0, 34.75, 36.0])
def test_the_break_in_the_middle_is_longer(points, theirs, want, seen):
    """打了 12 回合换边，从 0:44 数起。看见比分的时候只剩 0:29 到 0:25 了，也要照 0:44 往回算，不是刚开始"""
    (end, until), = play([seen], [(17.0, 44, 44)], hidden=[(10.0, seen)], points=points, theirs=theirs)
    assert abs(until - want) < .65 and end == until - clock.WALK


def test_the_picture_at_the_beginning_of_the_long_break():
    """第一眼看见的是 0:29，可是已经打了 12 回合：往回找 15 秒以前，画面整个换掉的那一下"""
    assert play([32.0], [(17.0, 44, 44)], {17.0: 90}, hidden=[(10.0, 32.0)], theirs=5) == [(10.75, 16.75)]


@pytest.mark.parametrize("first", [29, 44])
@pytest.mark.parametrize("seen", [24.5, 25.0, 25.25])
def test_a_score_that_is_noticed_a_little_late(seen, first):
    """比分挡住了一会儿：离下一回合只剩一两秒才看见的，往前挪到还剩 6 秒。这一回合还没数完的那几秒不能算进去"""
    for old in [], [(20.0, 6, 6.75)]:
        assert play([seen], [*old, (26.8, first, 25)], {26.75: 90}) == [(20.5, 26.5)]


@pytest.mark.parametrize("seen, count, jumps, want", [
    (40.0, (26.8, 29, 25), {26.75: 90}, (20.5, 26.5)),       # 早就是下一回合了，看见过它是什么时候开始的
    (40.0, (26.8, 44, 40), {26.75: 90}, (20.5, 26.5)),
    (45.0, (26.8, 44, 40), {26.75: 90}, (20.5, 26.5)),       # 只剩 26 秒了，看不出来是从 0:44 数下来的，也知道
    (10.0, (0.0, 20, 15), {}, (-15.5, -9.5)),                # 录像一开始就在下一回合里：从计时器往回算
    (10.0, (0.0, 40, 38), {}, (-10.5, -4.5)),                # 还剩 30 秒以上的，一定是从 0:44 数下来的
])
def test_a_score_that_is_noticed_in_the_next_round(seen, count, jumps, want):
    (end, until), = play([seen], [count], jumps)
    assert abs(end - want[0]) < .8 and abs(until - want[1]) < .8


def test_the_last_seconds_before_the_end_are_no_new_round():
    """刚分出输赢，计时器在数最后 7 秒：不是下一回合"""
    assert play([20.0], [(19.0, 8, 8), (26.8, 29, 25)], {26.75: 90}) == [(20.0, 26.5)]


def test_he_looks_at_something_else():
    """下一回合开始以前切出去看网页、开菜单了：那一段和坏画面一样绕开。画面还在动的是天太亮，比分看不清"""
    def away(*gone, much=50, still=1.0, more=(), **kw):
        rounds, out = aftermath([20.0], [(26.8, 29, 25)], {26.75: 90, **{a: much for a, _ in gone}}, hidden=[*gone, *more],
                                still=[(a + .25, a + .25 + still * (b - a - .25)) for a, b in gone], **kw)
        assert rounds == [(20.0, 26.5)]
        return out
    assert away((23.0, 26.75)) == [(22.5, 26.5)]             # 最后一张上已经盖着切换窗口的小图了，再往前一张
    assert away((17.0, 26.75)) == [(16.5, 26.5)]             # 还没分出输赢就切出去了
    assert away((17.0, 20.0)) == []                          # 分出输赢以前就回来了的不管
    assert away((23.0, 25.0)) == [(22.5, 25.0)] and away((23.0, 24.25)) == [(22.5, 24.25)]         # 看了一会儿，又回来了
    assert away((21.0, 22.5), (24.0, 26.75)) == [(20.5, 22.5), (23.5, 26.5)]
    assert away((23.0, 24.0)) == away((26.5, 26.75)) == away((23.0, 26.75), much=20) == []         # 只有一眨眼的，画面慢慢变的不算
    assert away((26.25, 26.75)) == [(25.75, 26.5)]           # 快开始了才切出去、没再回来的
    assert away((23.0, 26.75), still=.6) == [(22.5, 26.5)] and away((23.0, 26.75), still=.4) == []
    after = [(26.75, 80)]
    assert away((23.0, 26.75), points=13, more=after) == []                                        # 打完整场的，放 VICTORY 时也看不见比分，后来也没有
    assert away((23.0, 26.75), points=13) == away((23.0, 26.75), points=12, more=after) == [(22.5, 26.5)]         # 加时赛还没完


def test_which_pictures_are_still():
    """网页一点都不动；菜单后面的游戏还在动，可是暗下来了。画面亮着、只是站在那里没怎么动的，不算"""
    def one(light, by):
        a = np.full((2, 9, 16, 3), light, np.float32)
        change, still = clock.changes(np.concatenate([a, a[:1] + by]))
        assert change.tolist() == [0, by, 0] and still[0]
        return still[1]
    assert one(240, .5) and one(30, 5) and not one(90, 5) and not one(30, 12)


def test_a_recording_with_the_next_round(tmp_path, place):
    """10.5 秒赢了，17.25 秒回到出生点。那时还有人在说话，中间只停了一下：成品等他说完"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.07 jett 2k.mp4"), 26, [8.0, 10.0], scores=[(0, 6, 2), (10.5, 7, 2)],
                       clock=[(11.0, 6, 6), (17.25, 29, 5)], moved=[17.25], said=[(15.0, 17.3), (17.7, 18.7)])
    r, _ = scan.load(p, place.store, place.work)
    assert abs(r["changes"][0] - 10.5) < .3 and 16.7 < r["until"][0] < 17.3 and r["won"] == r["changes"]
    (_, over), = r["talk"]
    (one,), _, _, _ = highlights.plan(r, True, place.conf)
    assert one.segs[-1][1] == over and abs(over - 18.9) < .15


def test_a_recording_where_the_score_was_hidden(tmp_path, place):
    """比分 20 秒才看得见，计时器已经在数下一回合：其实 11 秒左右就分出输赢了"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.07 jett 1tap.mp4"), 28, [10.0], scores=[(0, 6, 2), (20, 7, 2)],
                       clock=[(17.25, 29, 8)], moved=[17.25])
    r, _ = scan.load(p, place.store, place.work)
    assert 10.5 < r["changes"][0] < 11.5 and 16.7 < r["until"][0] < 17.3


def test_modes_without_rounds_have_no_next_round(tmp_path, place):
    p = fake.recording(str(tmp_path / "Valorant 2026.01.07 jett 2k.mp4"), 14, [6.0, 8.0], scores=[(0, None, None)],
                       clock=[(1.0, 40, 12)])
    r, _ = scan.load(p, place.store, place.work)
    assert (r["won"], r["until"], r["away"]) == (None, [], [])
