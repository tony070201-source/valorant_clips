# -*- coding: utf-8 -*-
"""没改过名的录像里，哪些算高光。"""
import pytest

from clipper import files, pick
from clipper.cutter import TIMING
from clipper.enemy import Foe
from clipper.killfeed import Kill
from clipper.moves import Move

CONF = files.DEFAULTS


def kill(t, gun="vandal", headshot=False, fired=5, degrees=2.0, speed=20.0, number=0, first=None, foe=None,
         alive=(3, 3)):
    """一次普通的击杀：连开五枪，没甩枪，没爆头，两边人一样多"""
    k = Kill(t, number=number, gun=gun, headshot=headshot, alive=alive)
    k.move = Move(t - .1, t - .5 if first is None else first, fired, degrees, .1, speed)
    k.foe = foe
    return k


def clips(kills, conf=CONF, changes=(), named=False, name="Valorant 2026.01.01 - 10.00.00.01.DVR", won=(), damaged=()):
    """每个成品里有什么"""
    return [[s.kind for s in c] for c in pick.scenes(name, named, kills, list(changes), conf, won, damaged)]


def kinds(kills, *args, **more):
    return sum(clips(kills, *args, **more), [])


def slow(n):
    """一回合 n 杀，每 20 秒一个，都很普通"""
    return [kill(10 + 20 * i, number=i + 1 if i > 1 else 0) for i in range(n)]


def test_three_ordinary_kills_are_not_enough():
    assert kinds(slow(3)) == [] and kinds(slow(2)) == []
    assert kinds(slow(3), dict(CONF, plain_3k=True)) == ["3k"]
    assert kinds(slow(4)) == ["4k"] and kinds(slow(5)) == ["5k"]


@pytest.mark.parametrize("last", [
    kill(50, number=3, headshot=True, fired=1),                       # 一枪爆头
    kill(50, number=3, degrees=35, speed=400),                        # 甩枪
    kill(31.5, number=3),                                             # 1.5 秒里连着两个
    kill(50, number=3, gun="operator", foe=Foe(.2, 30, 40, 5, None)),     # 难打的狙
    kill(50, number=3, alive=(1, 3)),                                 # 一打三
    kill(50, number=3, alive=(3, 4)),                                 # 三打四
    kill(50, number=3, gun="marshal", headshot=True, fired=0),        # 小狙爆头
    kill(50, number=3, gun="ghost", headshot=True, fired=3),          # 手枪爆头，开了几枪都算
])
def test_three_kills_with_something_special(last):
    assert kinds(slow(2) + [last]) == ["3k"]


@pytest.mark.parametrize("last", [
    kill(50, number=3, alive=(4, 5)),                                 # 刚开始少一个人，很平常
    kill(50, number=3, alive=(2, 2)), kill(50, number=3, alive=(3, 1)), kill(50, number=3, alive=None),
    kill(50, number=3, gun="marshal"), kill(50, number=3, gun="ghost"),          # 没爆头
    kill(50, number=3, gun="operator", headshot=True), kill(50, number=3, headshot=True),
])
def test_three_kills_with_nothing_special(last):
    assert kinds(slow(2) + [last]) == []


def test_against_the_odds_is_only_for_whole_rounds():
    """单独一两杀不因为人少就剪；手枪开了几枪才爆头的也一样"""
    assert kinds([kill(10, alive=(1, 3))]) == [] and kinds([kill(10, alive=(2, 4)), kill(30, alive=(2, 3))]) == []
    assert kinds([kill(10, gun="ghost", headshot=True, fired=3)]) == []


def test_three_kills_in_a_few_seconds():
    a = [kill(10), kill(14), kill(18, number=3)]                      # 两两都隔 4 秒，但 8 秒里有三个
    assert kinds(a) == ["3k"]
    assert kinds([kill(10), kill(16), kill(22, number=3)]) == []


def test_three_kills_two_of_them_in_one_spray():
    a = [kill(10, first=9.5, fired=4), kill(13, first=9.5, fired=20), kill(50, number=3)]
    assert kinds(a) == ["3k"]


def test_spraying_from_one_to_the_next():
    one, two = kill(10, first=9.5, fired=4), kill(13, first=9.5, fired=20)
    assert kinds([one, two]) == ["transfer"]
    assert kinds([kill(10), kill(13)]) == []                          # 中间松过手
    assert kinds([one, kill(13, first=9.5, fired=20, gun="ghost")]) == []
    tap = kill(10, first=9.9, fired=1, headshot=True)
    assert kinds([tap, kill(13, first=9.9, fired=20)]) == ["transfer"]           # 同一段不剪两遍


def test_two_with_one_bullet():
    a, b = kill(10, gun="operator", fired=0), kill(10, gun="operator", fired=0)
    assert kinds([a, b]) == ["collateral"]
    assert kinds([a, kill(13, gun="operator", fired=0)]) == []
    a, b = kill(10, first=9.8, fired=2), kill(10, first=9.8, fired=2)
    assert kinds([a, b]) == ["collateral"]
    b.move = b.move._replace(shot=9.95)                               # 同时出现的提示，但不是同一发
    assert kinds([a, b]) != ["collateral"]


def test_one_tap_is_one_bullet_and_a_headshot():
    assert kinds([kill(10, fired=1, headshot=True)]) == ["1tap"]
    assert kinds([kill(10, fired=2, headshot=True)]) == []
    assert kinds([kill(10, fired=0, headshot=True)]) == []            # 看不清开了几枪，不乱算
    assert kinds([kill(10, fired=1)]) == []
    for gun in ("ghost", "sheriff", "marshal"):
        assert kinds([kill(10, fired=1, headshot=True, gun=gun)]) == ["1tap"]
    for gun in ("operator", "outlaw", "bucky", "knife", ""):
        assert kinds([kill(10, fired=1, headshot=True, gun=gun)]) == []
    assert kinds([kill(10, fired=1, headshot=True)], dict(CONF, one_tap=False)) == []


def test_every_large_flick_counts():
    assert kinds([kill(10, degrees=35, speed=400, fired=1)]) == ["flick"]
    assert kinds([kill(10, degrees=35, speed=400, fired=9)]) == ["flick"]
    assert kinds([kill(10, degrees=35, speed=60, fired=9)]) == []     # 慢慢转过去的不算
    assert kinds([kill(10, degrees=35, speed=400, fired=0)]) == []    # 不知道哪一枪打中的


def test_a_small_flick_needs_one_or_two_bullets():
    assert kinds([kill(10, degrees=12, speed=150, fired=2)]) == ["flick"]
    assert kinds([kill(10, degrees=12, speed=150, fired=3)]) == []
    assert kinds([kill(10, degrees=8, speed=400, fired=1)]) == []
    assert kinds([kill(10, degrees=12, speed=60, fired=1)]) == []


def test_flicks_with_a_scope_are_judged_differently():
    easy, hard = Foe(.45, 4, 5, 8, None), Foe(.3, 33, 50, 8, None)
    assert kinds([kill(10, gun="operator", degrees=35, speed=400, fired=1, foe=easy)]) == []
    assert kinds([kill(10, gun="operator", fired=1, foe=hard)]) == ["snipe"]
    assert kinds([kill(10, gun="operator", fired=1, foe=easy)], dict(CONF, snipe_points=0)) == ["snipe"]
    assert kinds([kill(10, gun="operator", fired=1)]) == []           # 没有画面可看


def test_what_makes_a_sniper_kill_hard():
    base = Foe(.4, 15, 20, 4, None)
    p = pick.difficulty(base)
    assert p < pick.difficulty(base._replace(seen=.25))               # 露头更短
    assert p < pick.difficulty(base._replace(aimed=28))               # 追得更远
    assert p < pick.difficulty(base._replace(speed=50))               # 跑得更快
    assert p < pick.difficulty(base._replace(size=2))                 # 更小
    assert pick.difficulty(base._replace(blind=.8)) == pytest.approx(p + 20)     # 刚被闪过
    assert pick.difficulty(base._replace(blind=1.5)) == p             # 早就看得见了
    assert pick.difficulty(base._replace(seen=1.2, blind=.3)) > pick.difficulty(base._replace(seen=1.2)) + 40
    assert pick.difficulty(base._replace(seen=.02)) < pick.difficulty(base._replace(seen=.1))    # 短得不可能
    assert pick.difficulty(Foe(0, 0, 0, 0, None)) == 100              # 根本看不见他
    assert pick.difficulty(Foe(1.5, 0, 0, 9, None)) == 0
    assert pick.difficulty(Foe(1.5, 30, 0, 9, None)) == pytest.approx(16)        # 早看见了，慢慢追过去的


TAP = dict(fired=1, headshot=True)
CHANGES = [30.0, 90.0]                       # 三个回合：0 到 30、30 到 90、90 以后


def test_several_scenes_in_one_recording():
    tap, flick = kill(100, **TAP), kill(120, degrees=40, speed=500, fired=1)
    a = [kill(50), kill(55), kill(60, number=3), kill(65, number=4), tap, flick]
    found = pick.scenes("Valorant 2026.01.01 - 10.00.00.01.DVR", False, a, CHANGES, CONF)
    assert [[(s.kind, s.short) for s in c] for c in found] == [[("4k", False)], [("1tap", True), ("flick", True)]]
    assert [pick.label(c) for c in found] == ["4k", "1tap + flick"]


def test_every_round_is_a_clip_of_its_own():
    """中间没看到一回合结束的，放在一起"""
    a = [kill(5), kill(10), kill(15, number=3), kill(20, number=4)]
    b = [kill(t, number=n) for t, n in ((45, 0), (50, 0), (55, 3), (60, 4))]
    late = [kill(170, **TAP), kill(120, degrees=40, speed=500, fired=1)][::-1]                     # 后一下离前一下不到 100 秒
    assert clips(a + b, changes=[30.0]) == [["4k"], ["4k"]] and clips(a + b) == [["4k", "4k"]]
    assert clips(a + b + late, changes=[30.0, 90.0]) == [["4k"], ["4k"], ["flick", "1tap"]]
    alone = [kill(40, **TAP)]                                 # 中间那一回合只有单独的一下，不要；两边还是分开
    assert clips(a + alone + late, changes=[30.0, 90.0]) == [["4k"], ["flick", "1tap"]]


@pytest.mark.parametrize("before", [[kill(10, **TAP)], [kill(10, degrees=40, speed=500, fired=1)],
                                    [kill(10, fired=6, first=9.6), kill(12, fired=6, first=9.6)]])
def test_the_rounds_before_the_real_clip_are_left_out(before):
    """录像存的是最后两分半，前面的回合是顺带录进来的，里面单独的几下不要"""
    assert kinds(before + [kill(120, **TAP)], changes=CHANGES) == ["1tap"]
    assert len(kinds(before + [kill(120, **TAP)], dict(CONF, leftovers=True), changes=CHANGES)) == 2
    assert len(kinds(before + [kill(120)], changes=CHANGES)) == 1             # 后面没有可剪的，那就是它了


@pytest.mark.parametrize("before, kind", [
    ([kill(5), kill(10), kill(15, number=3), kill(20, number=4)], "4k"),
    ([kill(5), kill(15), kill(16, number=3)], "3k"),
    ([kill(5, alive=(1, 2)), kill(15, alive=(1, 1))], "1v2"),
    ([kill(20, alive=(1, 1))], "1v1"), ([kill(15), kill(20, alive=(1, 1))], "1v1"), ([kill(20, alive=(1, 2))], "1v2")])
def test_whole_rounds_are_kept_wherever_they_are(before, kind):
    """3 杀以上的、残局（一杀就赢下来的也算），后面的回合里有没有可剪的都留"""
    assert kinds(before + [kill(120, **TAP)], changes=CHANGES, won=CHANGES[:1]) == [kind, "1tap"]


def test_only_a_later_round_pushes_out_an_earlier_one():
    """中间没有一回合结束的，还是同一回合；后面那些全在坏画面里剪不了的，不算"""
    a = [kill(10, **TAP), kill(12), kill(20), kill(25, number=3), kill(40, **TAP), kill(60, **TAP)]
    assert kinds(a[:1] + a[4:], changes=[30.0]) == ["1tap", "1tap"]
    assert kinds(a[:1] + a[4:]) == ["1tap", "1tap", "1tap"]
    assert kinds(a[:1] + a[4:], changes=[30.0], damaged=[(38.0, 61.0)]) == ["1tap"]
    assert kinds(a[:1] + a[4:], changes=[30.0], damaged=[(38.0, 50.0)]) == ["1tap"]
    numbered = [kill(5, **TAP), kill(6), kill(20), kill(21), kill(22, number=3)]        # 看数字是两组，中间没看到回合结束
    assert kinds(numbered) == ["1tap", "3k"] and kinds(numbered, changes=[9.0]) == ["3k"]


@pytest.mark.parametrize("alive, changes, won, kind", [
    ([(1, 2), (1, 1)], [40.0], [40.0], "1v2"),                                # 一打二赢了
    ([(1, 3), (1, 2)], [40.0], [], "1v3"),                                    # 打死两个，最后没赢，也算
    ([(1, 3), (1, 2)], [], [], "1v3"),
    ([(2, 2), (1, 1)], [32.0], [32.0], "1v1"),                                # 最后一个是一打一，赢了
    ([(1, 1)], [32.0], [32.0], "1v1"), ([(1, 1)], [29.0], [29.0], "1v1"),     # 比分比击杀提示早一点变也一样
    ([(1, 2)], [60.0], [60.0], "1v2"),                                        # 打死一个，拆完包赢的
    ([(1, 2)], [40.0], [], ""), ([(1, 1)], [40.0, 90.0], [90.0], ""),         # 打死一个，还是输了；下一回合才赢
    ([(1, 1)], [], [], ""), ([(1, 1)], [80.0], [80.0], ""),                   # 没看到这一回合结束
    ([(2, 2), (2, 1)], [32.0], [32.0], ""),                                   # 还有队友
    ([(1, 3), (1, 2)], [40.0], None, ""),                                     # 死斗，没有回合
    ([(1, 1), (1, 1)], [], [], ""),                                           # 死斗，两边一直都是一个
    ([None, None], [32.0], [32.0], ""),                                       # 看不清几打几
])
def test_the_last_one_alive(alive, changes, won, kind):
    kills = [kill(10 + 20 * i, alive=a) for i, a in enumerate(alive)]
    shift = 30 - kills[-1].t                                  # 最后一杀都放在 30 秒
    kills = [kill(k.t + shift, alive=k.alive) for k in kills]
    found = sum(pick.scenes("Valorant 2026.01.01 - 10.00.00.01.DVR", False, kills, changes, CONF, won), [])
    assert [s.kind for s in found] == [kind] * bool(kind)
    assert all(s.short == (len(alive) == 1) and len(s.kills) == len(alive) for s in found)


def test_what_is_never_cut_apart():
    """残局里隔得不太久的连着；用大招打死的，整个大招都留着；只有一杀、只剪几秒的不管这些"""
    a = [kill(10, alive=(3, 3)), kill(29, alive=(1, 3)), kill(45, alive=(1, 2)), kill(70, alive=(1, 1), gun="knife")]
    held = [["knife", 60.0, 69.5], ["knife", 90.0, 99.0], ["overdrive", 5.0, 20.0]]
    assert pick.whole(pick.Scene("4k", a, False), held, TIMING) == [(10, 29), (29, 45), (60.0, 69.5)]
    assert pick.whole(pick.Scene("4k", a, False), [], dict(TIMING, clutch_join=17.0)) == [(29, 45)]
    assert pick.whole(pick.Scene("2k", [kill(10), kill(25)], False), [], TIMING) == []            # 还有队友，不是残局
    assert pick.whole(pick.Scene("flick", a[3:], True), held, TIMING) == []
    assert pick.whole(pick.Scene("transfer", a[2:], True), held, TIMING) == [(60.0, 69.5)]


def test_holding_one_place_in_a_clutch():
    """残局里隔 20 到 25 秒的，中间一直守在同一个地方才连着；到处跑的、更久的、中间还有队友的，照旧剪开"""
    def linked(gap, stayed, alive=(1, 2), before=(1, 3), **timing):
        a, b = kill(10, alive=before), kill(10 + gap, alive=alive)
        b.stayed = stayed
        return pick.whole(pick.Scene("2k", [a, b], False), [], dict(TIMING, **timing)) == [(10, 10 + gap)]
    assert linked(20, None) and linked(20, .1) and linked(20.25, .8) and linked(25, 1.0)
    assert not linked(20.25, .79) and not linked(20.25, None) and not linked(25.25, 1.0) and not linked(22, 1.0, (2, 2))
    assert linked(20, None, before=(3, 3)) and not linked(22, 1.0, before=(3, 3)) and not linked(22, 1.0, before=None)
    assert linked(40, .9, clutch_stay=45) and not linked(22, 1.0, clutch_stay=0)


def test_put_away_and_taken_out_again():
    """飞刀收起来换了几秒枪又拿出来，还是同一个大招；隔太久、中间死了或者换了回合的，是两次"""
    s = pick.Scene("2k", [kill(46), kill(52, gun="knife")], False)
    held = [["knife", 36.0, 36.5], ["knife", 40.0, 44.0], ["overdrive", 45.0, 46.0], ["knife", 47.0, 55.0]]
    assert pick.whole(s, held, TIMING) == [(36.0, 55.0)]
    assert pick.whole(s, held, TIMING, {38.0: 44.75}) == [(40.0, 55.0)] and pick.whole(s, held, TIMING, {}, [43.8]) == [(47.0, 55.0)]
    twice = s._replace(kills=[kill(26, gun="knife"), *s.kills])
    assert pick.whole(twice, [["knife", 25.0, 37.0], ["knife", 47.0, 55.0]], TIMING) == [(25.0, 55.0)]
    assert pick.whole(twice, [["knife", 25.0, 36.5], ["knife", 47.0, 55.0]], TIMING) == [(47.0, 55.0), (25.0, 36.5)]


def test_carried_around_for_a_long_time():
    """拿出来 10 秒以内打死第一个的，从拿出来开始留；更久的，前面那段跑路不要，和平时一样从第一杀前 6 秒开始。
    收回去又拿出来的，从 10 秒以内的那一次算起。打死第一个以后，中间可以等到 20 秒"""
    s = pick.Scene("2k", [kill(50, gun="knife"), kill(52, gun="knife")], False)
    assert pick.whole(s, [["knife", 40.0, 55.0]], TIMING) == [(40.0, 55.0)]
    assert pick.whole(s, [["knife", 39.5, 55.0]], TIMING) == [(50, 55.0)]
    assert pick.whole(s, [["knife", 39.5, 41.0], ["knife", 43.0, 55.0]], TIMING) == [(43.0, 55.0)]
    more = s._replace(kills=[kill(26), *s.kills])
    assert pick.whole(more, [["knife", 30.0, 36.0], ["knife", 41.0, 55.0]], TIMING) == [(30.0, 55.0)]
    assert pick.whole(more, [["knife", 29.5, 36.0], ["knife", 41.0, 55.0]], TIMING) == [(41.0, 55.0)]
    assert pick.whole(more, [["knife", 12.0, 55.0]], TIMING) == [(26, 55.0)]        # 第一杀不是用它打的，也一样
    assert pick.whole(more, [["knife", 12.0, 34.0], ["knife", 41.0, 55.0]], TIMING) == [(26, 55.0)]        # 后来收起来过几秒


@pytest.mark.parametrize("changes, deaths, end", [
    ([48.0], [], 54.75), ([50.0], [], 56.75),                 # 过了一会儿才分出输赢
    ([], [46.0], 48.5), ([48.0], [46.0], 48.5),               # 自己也死了：不等这一回合完
    ([46.0], [47.0], 52.75),                                  # 分出输赢以后才死的不管
    ([5.0, 48.0], [6.0], 54.75), ([5.0], [6.0, 46.0], 48.5),  # 早就过去了的也不管
    ([51.0], [25.0, 52.0], None), ([29.5], [], None),         # 隔得太久了；比分比最后一杀先变
    ([29.5], [36.0], None), ([36.0], [29.8], None),           # 已经分出输赢了才死的；和他同时倒下的
    ([46.0], [46.3], 48.8),                                   # 他一死就输了，看着是比分先变
])
def test_the_end_of_a_clutch_stays_in(changes, deaths, end):
    """留到下一回合开始以前。自己死了的，剪的时候还会多留一秒，是死后 3.5 秒"""
    last, rounds = pick.Scene("1v3", [kill(20, alive=(1, 3)), kill(30, alive=(1, 2))], False), {c: c + 6.75 for c in changes}
    assert pick.whole(last, [], TIMING, rounds, deaths) == [(20, 30)] + ([(30, end)] if end else [])
    mates = pick.Scene("4k", [kill(20, alive=(2, 3)), kill(30, alive=(2, 2))], False)
    assert pick.whole(mates, [], TIMING, rounds, deaths) == []
    assert pick.whole(last._replace(short=True), [], TIMING, rounds, deaths) == []               # 只剪几秒的不等结局
    assert pick.whole(last, [], TIMING, {23.0: 29.75}, [36.0]) == [(20, 30)]                     # 早就分出输赢了，后来死的不管
    assert pick.whole(last, [], TIMING, {46.0: 52.75}, [46.3], [46.0]) == [(20, 30), (30, 52.75)]            # 赢了以后才死的


def test_died_with_the_ultimate_in_hand():
    s = pick.Scene("2k", [kill(50, gun="knife"), kill(52, gun="knife")], False)
    assert pick.whole(s, [["knife", 45.0, 60.0]], TIMING, deaths=[60.5]) == [(45.0, 63.0)]        # 死后 3.5 秒，另外一秒剪的时候加
    assert pick.whole(s, [["knife", 45.0, 60.0]], TIMING, deaths=[44.0, 62.5]) == [(45.0, 60.0)]


def test_three_ordinary_kills_with_a_won_duel_at_the_end():
    a = slow(2) + [kill(50, number=3, alive=(1, 1))]
    assert kinds(a, changes=[52.0], won=[52.0]) == ["3k"] and kinds(a) == [] and kinds(a, changes=[52.0]) == []


HARD = dict(degrees=40, speed=500, fired=1)


SWEEP = [kill(10, first=9.5, fired=4), kill(13, first=9.5, fired=20)]


@pytest.mark.parametrize("kills, found", [
    (slow(3) + [kill(80, number=4), kill(100, number=5)], []),                      # 死斗里一直打，凑够几杀很平常
    ([kill(10, alive=(1, 1)), kill(12), kill(14, number=3), kill(16, number=4)], []),        # 连着打的，“残局”，也一样
    ([kill(10), kill(20, **HARD), kill(30), kill(130, **TAP)], ["flick", "1tap"]),
    (SWEEP + [kill(80, gun="operator", foe=Foe(.2, 30, 40, 5, None))], ["transfer", "snipe"]),
    ([kill(5, **TAP)] + SWEEP + [kill(80)], ["1tap", "transfer"]),                  # 后面还有普通的，不算
])
def test_modes_without_rounds_keep_only_the_last_hard_one(kills, found):
    """死斗这些没有回合的模式，和平时单独的几下一样看，每一下只剪几秒。录像是刚打完就存的，所以只要最后那一下难打的"""
    assert clips(kills, won=None) == [found[-1:]] * bool(found)
    assert clips(kills, dict(CONF, leftovers=True), won=None) == [found] * bool(found)        # 设置里写了前面的也要的，都放在一个成品里
    assert all(s.short for c in pick.scenes("Valorant 2026.01.01 - 10.00.00.01.DVR", False, kills, [], CONF, None) for s in c)


def test_three_in_one_spray_belong_together():
    """一梭子扫死三个的是一处，不能只留下后面两个"""
    spray = [kill(10, first=9.0, fired=5), kill(13.4, first=9.0, fired=45), kill(15.5, first=9.0, fired=70)]
    for found, more in (["flick", "transfer"], dict(leftovers=True)), (["transfer"], {}):
        (one,) = pick.scenes("Valorant 2026.01.01 - 10.00.00.01.DVR", False, [kill(2, **HARD)] + spray, [], dict(CONF, **more), None)
        assert [s.kind for s in one] == found and [k.time for k in one[-1].kills] == [10, 13.4, 15.5]


def test_a_named_recording_without_rounds():
    """改过名的死斗也只要最后那一下难打的。名字里写了几杀的，还是找那一回合；一下难打的都没有的，照样剪最后一回合，不会什么都没有"""
    def found(name, kills, **more):
        return [[(s.kind, s.short) for s in c] for c in pick.scenes("Valorant 2026.01.01 " + name, True, kills, [], CONF, None, **more)]
    plain = slow(3) + [kill(70, number=4)]
    some = plain + [kill(80, number=5, **HARD)]
    assert found("deathmatch flick", some) == [[("flick", True)]] and found("deathmatch 5k", some) == [[("5k", False)]]
    assert found("deathmatch flick", some + [kill(90, number=6, **TAP)]) == [[("1tap", True)]]
    assert found("deathmatch", plain) == [[("4k", False)]] and found("deathmatch", [kill(9)]) == [[("1k", True)]]
    assert found("deathmatch flick", some, damaged=[(75.0, 85.0)]) == [[("5k", False)]]       # 难打的那一下在坏画面里，剪不了


def test_a_named_recording_follows_its_name():
    a = slow(3) + [kill(100, fired=1)]
    assert kinds(a, named=True, name="Valorant 2026.01.01 jett 3k") == ["3k"]
    assert kinds(a, named=True, name="Valorant 2026.01.01 jett 1tap") == ["1k"]       # 最后有击杀的那一回合


def test_a_name_with_two_counts_gives_two_clips():
    """名字里写了 4k+2k 的，两个回合各剪一个，中间不管别的回合；没看到前一回合结束的，还是放在一起"""
    a = [kill(10), kill(14), kill(18, number=3), kill(22, number=4), kill(60, **TAP), kill(100), kill(104)]
    found = lambda name, kills, changes: [[(s.kind, s.kills[0].time, s.short) for s in c] for c in
                                          pick.scenes("Valorant 2026.01.01 " + name, True, kills, changes, CONF)]
    assert found("jett 4k+2k", a, [25.0, 70.0]) == [[("4k", 10, False)], [("2k", 100, False)]]
    assert found("jett 4k", a, [25.0, 70.0]) == found("jett 4k+3k", a, [25.0, 70.0]) == [[("4k", 10, False)]]
    assert found("jett 4k+2k", a[:4] + a[5:], []) == [[("4k", 10, False), ("2k", 100, False)]]


def test_a_named_recording_with_one_kill_is_cut_very_short():
    (one,), = pick.scenes("Valorant 2026.01.01 jett 1tap", True, [kill(100)], [], CONF)
    (two,), = pick.scenes("Valorant 2026.01.01 jett 2k", True, [kill(100), kill(104)], [], CONF)
    assert (one.kind, one.short, two.kind, two.short) == ("1k", True, "2k", False)


def test_what_was_not_recorded_is_not_a_scene():
    k = kill(0, fired=1, headshot=True)
    k.early = True
    assert kinds([k]) == []
