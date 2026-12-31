# -*- coding: utf-8 -*-
"""手上拿的是不是大招，自己什么时候死的。"""
import numpy as np
import pytest

import fake
from clipper import ability, highlights, killfeed, scan

NAMES = ["knife", "overdrive", "tour de force"]


@pytest.mark.parametrize("name", NAMES)
def test_knows_the_ability_in_the_hand(name):
    a = fake.corner(name)
    assert ability.in_hand(a) == name
    assert ability.in_hand(np.roll(a, (1, -2), (0, 1))) == name                   # 位置差一两格
    noisy = np.clip(a + np.random.default_rng(1).normal(0, 12, a.shape), 0, 255)
    assert ability.in_hand(noisy.astype(np.uint8)) == name


def test_other_things_in_that_corner():
    noise = np.random.default_rng(2).integers(0, 255, (60, 160, 3))
    for a in [fake.ammo(n) for n in (0, 5, 12, 25, 30)] + [noise, np.full((60, 160, 3), 240.0), np.zeros((60, 160, 3))]:
        assert ability.in_hand(a) == ""
    assert ability.in_hand(fake.reserve(0)) == "tour de force"
    assert {ability.in_hand(fake.reserve(n)) for n in (3, 5, 9, 10, 20, 75, 100)} == {""}


def test_stretches_bridge_what_was_covered():
    t = np.arange(0, 20, .5)
    held = ["knife" if 3 <= x <= 12 and not 6 < x < 8 or x == 18 else "" for x in t]      # 中间被烟挡住两秒，后来闪了一下
    assert ability.stretches(t, held) == [["knife", 3.0, 12.0]]
    held = ["knife" if 3 <= x <= 5 or 9 <= x <= 12 else "" for x in t]                     # 收起来过，是两次
    assert ability.stretches(t, held) == [["knife", 3.0, 5.0], ["knife", 9.0, 12.0]]


def feed(*rows):
    a = np.full((280, 720, 3), 100, np.uint8)
    for i, r in enumerate(rows):
        a[4 + 39 * i:38 + 39 * i, 720 - r.shape[1]:] = r[..., :3]
    return a


def test_the_row_of_his_own_death():
    kill, mate = fake.feed_row(1), fake.feed_row(2, mine=False)
    assert killfeed.find_fall(feed(kill, mate)) is None and killfeed.find_fall(feed()) is None
    assert killfeed.find_fall(feed(mate[:, ::-1])) is None                          # 队友被打死，没有黄边
    assert killfeed.find_fall(feed(kill, fake.fall_row(3))) < .05
    assert killfeed.find_fall(feed(fake.fall_row(3, ring=True))) > .15
    assert [killfeed.find_fall(feed(fake.fall_row(3, without=x))) for x in ("red", "lines", "frame")] == [None] * 3
    assert killfeed.find_rows(feed(fake.fall_row(3))) == []                          # 不会当成自己的击杀


def test_when_he_died():
    t = np.arange(0, 40, .5)
    seen = [0.0 if 5 <= x < 9.5 and x != 7 or 20 <= x < 24.5 else .2 if 30 <= x < 34 else None for x in t]
    seen[int(14.5 / .5)] = 0.0                                 # 只闪了一下
    assert killfeed.deaths(t, seen) == [5.0, 20.0]             # 30 秒那次有圆圈：大招里倒下，不是真死


def test_a_recording_with_an_ability_and_a_death(tmp_path, place):
    p = fake.recording(str(tmp_path / "Valorant 2026.01.06 jett 2k.mp4"), 27, [12.0, 17.0], gun="knife",
                       held=[("knife", 4.0, 21.0)], died=[21.0])
    r, _ = scan.load(p, place.store, place.work)
    assert [round(k["t"]) for k in r["kills"]] == [12, 17] and [round(t) for t in r["deaths"]] == [21]
    (name, a, b), = r["held"]
    assert name == "knife" and abs(a - 4) < .5 and abs(b - 21) < .5

    def kept(r):
        (found, segs), = highlights.plan(r, True, place.conf)[0]
        return segs
    (a, b), = kept(r)
    assert abs(a - 3) < .6 and abs(b - 24.5) < .6              # 从拿出来前 1 秒，到死后 3.5 秒
    (a, b), = kept(dict(r, held=[]))
    assert abs(a - 6) < .6 and abs(b - 24.5) < .6              # 没拿大招的：从第一杀前 6 秒，也是到死后 3.5 秒
    clutch = dict(r, held=[], deaths=[], changes=[36.0], kills=[dict(k, alive=[1, 2]) for k in r["kills"]])
    ends = [kept(x)[-1][1] for x in (
        dict(r, changes=[23.5], won=[23.5]),                  # 死了以后队友赢下来了：不等
        dict(r, held=[], deaths=[18.0], changes=[20.5], won=[20.5]), dict(r, held=[], deaths=[18.0], changes=[20.5]),
        clutch, dict(clutch, changes=[38.0]),                 # 残局多等一会儿，这里等到录像结束；再久就不等了
        dict(clutch, deaths=[20.0]))]                         # 残局里自己死了，也不等
    assert np.abs(np.array(ends) - (24.5, 24.0, 21.5, 27.0, 23.0, 23.5)).max() < .6  # 刚杀完就赢了的才留到赢
