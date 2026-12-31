# -*- coding: utf-8 -*-
"""认击杀、分回合：一条提示只算一次，别人的不算，游戏标的数字要读对、用上。"""
import numpy as np
import pytest

from clipper import killfeed, rounds
from clipper.killfeed import Kill
from clipper.shapes import SHAPES, unit
from fake import SHOWN, feed, feed_row


def watch(notices, end=20.0, hidden=(), step=.25):
    """notices: [(出现时间, feed_row 画的一行)]。每 0.25 秒看一眼，返回认出的击杀。
    hidden: 这几段时间里提示被别的画面挡住"""
    times = np.arange(0, end, step)
    rows = []
    for i, t in enumerate(times):
        live = [r for t0, r in notices if t0 <= t < t0 + SHOWN]
        if any(a <= t < b for a, b in hidden):
            live = []
        rows.append(killfeed.find_rows(feed(list(enumerate(live)), i)))
    return killfeed.follow(times, rows)


def look_at(pictures, step=.25):
    """pictures: 每隔 step 秒一张，每张是 [(第几行, feed_row 画的一行)]"""
    rows = [killfeed.find_rows(feed(p, i)) for i, p in enumerate(pictures)]
    return killfeed.follow(np.arange(len(rows)) * step, rows)


def test_every_notice_counts_once_while_it_moves_up():
    kills = watch([(3.0, feed_row(1)), (4.5, feed_row(2)), (5.0, feed_row(3, number=3))])
    assert [round(k.t, 2) for k in kills] == [3.0, 4.5, 5.0]
    assert [k.number for k in kills] == [0, 0, 3]
    assert not any(k.early or k.ult for k in kills)


@pytest.mark.parametrize("smear", [False, True])
def test_other_peoples_kills_do_not_count(smear):
    """队友的击杀、我只是助攻的、队友的角色是黄头发的，都不是我的；边缘糊了也一样"""
    kills = watch([(2.0, feed_row(1, mine=False, smear=smear)),
                   (3.0, feed_row(2, mine=False, assist=True, smear=smear)), (4.0, feed_row(3))])
    assert [round(k.t, 2) for k in kills] == [4.0]


def test_a_revived_enemy_can_be_killed_twice():
    """同一个人被复活后又被打死：两条提示的名字头像一模一样，还同时在屏幕上"""
    kills = watch([(3.0, feed_row(7, number=3)), (6.0, feed_row(7, number=4))])
    assert [(round(k.t, 2), k.number) for k in kills] == [(3.0, 3), (6.0, 4)]


def test_a_notice_never_moves_down():
    """第一条刚消失，同一个人又被打死，新的提示出现在更下面：是新的一杀"""
    one, mate = feed_row(7), feed_row(8, mine=False)
    kills = look_at([[]] * 4 + [[(0, one)]] * 10 + [[(0, mate), (1, one)]] * 10 + [[]] * 8)
    assert [round(k.t, 2) for k in kills] == [1.0, 3.5]


def test_a_notice_hidden_for_a_moment_is_still_the_same():
    assert len(watch([(3.0, feed_row(5))], hidden=[(4.0, 6.5)])) == 1


def test_a_notice_leaving_the_statistics_is_still_the_same():
    """第四行往下，对方的名字和头像会被统计图盖住；挪上去以后才看得清，还是同一条"""
    mates = [feed_row(20 + i, mine=False) for i in range(3)]
    low = list(enumerate(mates)) + [(3, feed_row(5))]
    up = list(enumerate(mates[1:])) + [(2, feed_row(5))]
    rows = [killfeed.find_rows(feed(p, i, stats=True)) for i, p in enumerate([[]] * 4 + [low] * 8 + [up] * 8)]
    assert [k.t for k in killfeed.follow(np.arange(20) * .25, rows)] == [1.0]


def test_the_place_decides_when_the_victim_is_hard_to_read():
    """名字和头像大半被盖住时，黄框左边和红绿交界的位置一样，才是同一条"""
    a, other = [killfeed.find_rows(feed([(2, feed_row(n))]))[0] for n in (5, 6)]
    blurred = a._replace(slot=1, name=unit(a.name + 3 * other.name), face=other.face)
    seen = killfeed.Notice(1.0, .75, a)
    assert seen.match(1.25, blurred) > 0
    assert seen.match(1.25, blurred._replace(left=a.left + 12)) == 0


def test_a_row_noticed_late_does_not_break_the_order():
    """上面队友的那一行先是没看清，后来才认出来：下面我的那一条不能因此断成两条"""
    mate, me = feed_row(1, mine=False, smear=True), feed_row(2)
    kills = look_at([[]] * 4 + [[(1, me)]] * 4 + [[(0, mate), (1, me)]] * 12)
    assert [round(k.t, 2) for k in kills] == [1.0]


def test_two_notices_at_once_never_share_a_number():
    """同一条被盖住一部分，又被当成新的一条：两条都标着 III，其实是一杀"""
    assert len(watch([(3.0, feed_row(5, number=3)), (4.0, feed_row(6, number=3))])) == 1


def test_a_clip_playing_inside_a_window_does_not_count():
    """回看以前的片段时，录像里的录像也有击杀提示，但它不会贴到屏幕最右边"""
    small = np.concatenate([feed_row(3), np.zeros((34, 70, 4))], 1)
    assert watch([(2.0, small)], end=8) == []


@pytest.mark.parametrize("n", [0, 3, 4, 5, 6, 7, 8, 9, 10])
def test_reads_the_number_beside_the_portrait(n):
    assert [k.number for k in watch([(1.0, feed_row(9, number=n))], end=7)] == [n]


def test_something_that_looks_like_a_number_once_is_not_one():
    plain, odd = [(0, feed_row(9))], [(0, feed_row(9, number=10))]
    assert [k.number for k in look_at([[]] * 2 + [plain] * 9 + [odd] + [plain] * 9)] == [0]


def test_a_victim_in_ultimate_is_marked():
    assert [k.ult for k in watch([(1.0, feed_row(4, ult=True)), (2.0, feed_row(5))], end=8)] == [True, False]


GUNS = sorted({name for name, _ in SHAPES["gun"]})


@pytest.mark.parametrize("headshot, wall", [(False, False), (True, False), (False, True), (True, True)])
def test_recognises_the_weapon(headshot, wall):
    for i, gun in enumerate(GUNS):
        k, = watch([(1.0, feed_row(i, gun=gun, headshot=headshot, wall=wall))], end=3)
        assert (k.gun, k.headshot, k.wall) == (gun, headshot, wall)


def test_an_ability_is_not_a_weapon():
    k, = watch([(1.0, feed_row(2))], end=3)
    assert (k.gun, k.headshot, k.wall) == ("", False, False)


def test_notices_already_there_at_the_start_are_marked():
    assert [k.early for k in watch([(-2.0, feed_row(1)), (3.0, feed_row(2))], end=9)] == [True, False]


def times(groups):
    return [[k.t for k in g] for g in groups]


def test_the_numbers_overrule_a_wrong_score_change():
    """比分那里看错了，但第四杀标着 IV，说明四杀是同一回合"""
    kills = [Kill(77.2), Kill(107.2), Kill(110.2, number=3), Kill(143.8, number=4)]
    assert times(rounds.split_rounds(kills, [111.0, 114.5])) == [[77.2, 107.2, 110.2, 143.8]]


def test_a_missing_number_means_a_new_round():
    kills = [Kill(10), Kill(20), Kill(30, number=3), Kill(45), Kill(50)]
    assert times(rounds.split_rounds(kills, [])) == [[10, 20, 30], [45, 50]]
    kills = [Kill(5), Kill(40), Kill(50), Kill(60, number=3)]
    assert times(rounds.split_rounds(kills, [])) == [[5], [40, 50, 60]]


def test_a_smaller_number_means_a_new_round():
    assert times(rounds.split_rounds([Kill(10, number=4), Kill(30, number=3)], [])) == [[10], [30]]


def test_the_score_decides_when_there_are_no_numbers():
    kills = [Kill(10), Kill(40)]
    assert times(rounds.split_rounds(kills, [20.0])) == [[10], [40]]
    assert times(rounds.split_rounds(kills, [])) == [[10, 40]]
    assert times(rounds.split_rounds([Kill(10), Kill(18)], [11.0])) == [[10, 18]]     # 回合刚结束还能打
    assert times(rounds.split_rounds([Kill(18), Kill(50)], [11.0])) == [[18], [50]]     # 那也还是上一回合的
    assert times(rounds.split_rounds([Kill(10), Kill(130)], [])) == [[10], [130]]


def test_recording_that_begins_in_the_middle_of_a_round():
    kills = [Kill(10, number=3), Kill(20, number=4)]
    groups = rounds.split_rounds(kills, [])
    assert times(groups) == [[10, 20]] and rounds.count(groups[0]) == 2


def test_the_first_kill_after_coming_back():
    """死了以后 14.8 秒以内打死的第一个，才算是活过来打死的"""
    assert rounds.comebacks([10.0, 30.0, 33.0, 60.0], [20.0, 48.0]) == {30.0: 20.0, 60.0: 48.0}
    assert rounds.comebacks([10.0, 34.75], [20.0]) == {34.75: 20.0}
    assert rounds.comebacks([10.0, 35.0], [20.0]) == rounds.comebacks([20.0], [20.0]) == rounds.comebacks([], [20.0]) == {}
    assert rounds.comebacks([30.0], [25.0, 20.0]) == {30.0: 25.0}           # 又死了一次的，看后一次
    assert rounds.comebacks([20.5, 33.0], [20.0]) == {33.0: 20.0} and rounds.comebacks([20.75, 33.0], [20.0]) == {20.75: 20.0}      # 同时打死对方的不算


def test_more_than_five_in_a_round():
    """有人被复活就会超过五杀；死斗里数字一直往上数"""
    kills = [Kill(10), Kill(12)] + [Kill(20 + i, number=i) for i in range(3, 9)]
    assert [rounds.count(g) for g in rounds.split_rounds(kills, [])] == [8]


def test_a_victim_in_ultimate_stays_in_the_clip_but_is_not_counted():
    kills = [Kill(60, ult=True), Kill(62), Kill(66), Kill(80, number=3)]
    groups = rounds.split_rounds(kills, [18.0])
    assert times(groups) == [[60, 62, 66, 80]] and rounds.count(groups[0]) == 3


def test_choosing_a_round():
    a, b, c = [Kill(1), Kill(2), Kill(3)], [Kill(20), Kill(21), Kill(22), Kill(23)], [Kill(60)]
    which = lambda some, *wants: ["abc"[[a, b, c].index(g)] for g in rounds.choose(some, wants)]
    assert which([a, b, c], 3) == ["b"]                       # 够 3 杀的里面取靠后的
    assert which([a, b, c]) == ["c"]                          # 名字没写几杀：最后有击杀的
    assert which([a, c], 5) == ["a"]                          # 都不够数：取最多的
    assert which([], 3) == which([]) == []


def test_a_name_that_speaks_of_several_rounds():
    """4k+2k：两个回合都要，按录像里的顺序。后面那个数要真有够数的回合，凑不够的不拿别的来充数"""
    a, b, c, d = [Kill(1), Kill(2)], [Kill(20), Kill(21), Kill(22), Kill(23)], [Kill(60), Kill(61)], [Kill(90)]
    which = lambda some, *wants: ["abcd"[[a, b, c, d].index(g)] for g in rounds.choose(some, wants)]
    assert which([a, b, c, d], 4, 2) == ["b", "c"] and which([a, b], 4, 2) == ["a", "b"]
    assert which([a, b, c, d], 2, 2) == ["b", "c"] and which([a, b, c, d], 4, 2, 2) == ["a", "b", "c"]
    assert which([b, d], 4, 2) == ["b"] and which([a], 4, 2) == ["a"]


@pytest.mark.parametrize("name, wants", [("Valorant 2026.01.01 jett 4k", [4]), ("neon ACE", [5]), ("clove 1v5", [5]),
                                         ("jett 1v4 5k", [5]), ("2k then 4k", [4, 2]), ("3k+3k", [3, 3]), ("op flick", []),
                                         ("ace+2k", [5, 2]), ("jett 5k ace", [5]), ("neon 1v5 ace", [5]),
                                         ("jett 6k ace", [6]), ("jett 4k 12k", [4]), ("jett 10k", []), ("jett 0k", [])])
def test_kill_count_in_the_name(name, wants):
    assert rounds.hints(name) == wants
