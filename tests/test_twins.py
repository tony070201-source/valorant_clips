# -*- coding: utf-8 -*-
"""同一段存了好几遍的录像只剪一份。"""
from clipper import twins

NOW = 1.7e9
KILLS = [(30.0, "vandal"), (60.0, "ghost"), (64.0, "vandal")]


def clip(name, began, kills=KILLS, end=100.0, place=(300, 580), named=False, done=False, cut=None, failed=False):
    """began: 比 NOW 晚几秒开始录的。kills 和 cut 的时间从 NOW 算起；cut 是成品里的那几杀，不写就是每一杀"""
    ks = [dict(t=t - began, gun=g, headshot=False, wall=False, early=False, place=list(place)) for t, g in kills]
    r = dict(name=name, start=0.0, info=dict(end=end), kills=[k for k in ks if 0 < k["t"] < end])
    times = [k["t"] for k in r["kills"]] if cut is None else [t - began for t in cut]
    return twins.Clip(r, NOW + began + end, named, done, failed, times)


def test_keeps_the_newest_of_three():
    a, b, c = clip("a", 0), clip("b", 2), clip("c", 6)
    assert twins.spare([a, c, b]) == {"a": "c", "b": "c"}


def test_other_recordings_are_left_alone():
    a = clip("a", 0)
    for b in (clip("b", 4, [(30.0, "vandal"), (60.6, "ghost"), (64.0, "vandal")]),       # 差了半秒多
              clip("b", 4, [(30.0, "vandal"), (60.0, "sheriff"), (64.0, "vandal")]),     # 枪不一样
              clip("b", 4, KILLS[:2]), clip("b", 4, KILLS + [(80.0, "vandal")]),         # 少一杀、多一杀
              clip("b", 4, place=(300, 590)),                                            # 名字的长短不一样
              clip("b", 500, [(t + 500, g) for t, g in KILLS]),                          # 很像，可是是后来录的
              clip("b", 40, [(t + 20, g) for t, g in KILLS])):                           # 存盘时间对不上
        assert twins.spare([a, b]) == {}


def test_the_older_one_stays_when_the_newer_one_misses_something():
    new = clip("b", 45)                                        # 第二次存的时候，第一杀已经不在里面了
    assert twins.spare([clip("a", 0), new]) == {}
    assert twins.spare([clip("a", 0, cut=[60.0, 64.0]), new]) == {"a": "b"}              # 第一杀本来就不剪


def test_saved_after_one_round_and_again_after_the_next():
    """新的录像里两回合都有，可是只剪后面那一回合：前面那一回合要从旧的里剪"""
    old, late = clip("a", 0, end=70.0), [(130.0, "phantom"), (133.0, "phantom")]
    assert twins.spare([old, clip("b", 0, KILLS + late, 150.0, cut=[130.0, 133.0])]) == {}
    assert twins.spare([old, clip("b", 0, KILLS + late, 150.0)]) == {"a": "b"}


def test_named_ones_are_always_kept():
    name = clip("jett 3k", 0, named=True)
    assert twins.spare([clip("b", 5), name]) == {"b": "jett 3k"}
    assert twins.spare([name, clip("c", 3, named=True)]) == {}


def test_what_was_cut_before_counts_too():
    a, b = clip("a", 0, done=True), clip("b", 5)
    assert twins.spare([b, a]) == {"b": "a"} and twins.spare([a, b._replace(done=True)]) == {}
    assert twins.spare([b, a._replace(times=[])]) == {}


def test_the_next_one_takes_over_when_cutting_failed():
    a, b, c = clip("a", 0), clip("b", 2), clip("c", 6, failed=True)
    assert twins.spare([a, b, c]) == {"a": "b", "c": "b"}


def test_two_that_hardly_overlap():
    """一个刚录完，另一个才开始：两次很像的击杀不是同一次"""
    a = clip("a", 0, [(96.0, "vandal")])
    assert twins.spare([a, clip("b", 101, [(104.0, "vandal")])]) == {}
    assert twins.spare([a, clip("b", 95, [(96.0, "vandal")])]) == {}                   # 只有 5 秒是两个都录到的
    assert twins.spare([a, clip("b", 80, [(96.0, "vandal")])]) == {"a": "b"}


def test_two_kills_that_look_the_same():
    """旧的里有两次一样的击杀，新的里只有后一次：要对上存盘时间的那一次"""
    a = clip("a", 0, [(30.0, "vandal"), (140.0, "vandal")], 160.0, cut=[140.0])
    assert twins.spare([a, clip("b", 60, [(140.0, "vandal")], 110.0)]) == {"a": "b"}
