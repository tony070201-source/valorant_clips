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


def screen(left, back=(90, 85, 80)):
    """整屏小图，最下面一排是四个技能，left 是各剩几成"""
    a = np.full((180, 320, 3), back, float)
    bar = fake.abilities(left)
    a[162:] += (bar[..., :3] - a[162:]) * bar[..., 3:] / 255
    return np.clip(a + np.random.default_rng(5).normal(0, 6, a.shape), 0, 255).astype(np.uint8)


def test_how_much_is_left_of_every_ability():
    assert np.allclose(ability.charges(screen((1, .5, 0, 1))), (1, .5, 0, 1), atol=.12)
    assert ability.charges(screen((1, 1, 1, 1), back=(60, 180, 120))) == [None] * 4                # 站在绿的东西前面，看不出来
    assert np.allclose(ability.charges(screen((0, 0, 0, 0), back=(230, 235, 240))), 0, atol=.12)   # 灰白的、蓝的不算绿
    assert np.allclose(ability.charges(screen((0, 1, 0, 1), back=(50, 130, 230))), (0, 1, 0, 1), atol=.12)


def beside(lit, back=(90, 85, 80), shown=1.0):
    """整屏小图，右边是那一列武器，lit 是拿着哪样；shown 是出来了几成，0 就是没出来"""
    a, w = np.full((180, 320, 3), back, float), fake.weapons(lit)
    a[ability.LIST] += (w[..., :3] - a[ability.LIST]) * w[..., 3:] / 255 * shown
    return np.clip(a + np.random.default_rng(6).normal(0, 6, a.shape), 0, 255).astype(np.uint8)


@pytest.mark.parametrize("back", [(90, 85, 80), (30, 35, 50), (150, 140, 130)])
def test_what_he_has_in_his_hand(back):
    """右边那一列武器：拿着哪样，哪样就是亮的；一样都不亮，手上在忙别的"""
    assert [ability.hands(beside(x, back)) for x in ("knife", "pistol", "rifle", "")] == ["knife", "", "", "busy"]
    assert ability.hands(beside("knife", back, 0)) == ability.hands(beside("", back, 0)) == ""            # 收起来了


def test_other_things_where_the_weapons_are():
    noise = np.random.default_rng(3).integers(0, 255, (180, 320, 3)).astype(np.uint8)
    bright, line = np.full((180, 320, 3), 80, np.uint8), beside("")
    bright[110:114, 270:316] = 250                                                   # 刀那里正好有一条亮的
    line[ability.LIST][:, 42:48] = 90                                                # 右边那条线没有
    post = np.full((180, 320, 3), 60, np.uint8)
    post[:, 289:301] = 255                                                           # 一根很亮的柱子
    assert [ability.hands(a) for a in (noise, bright, line, post, np.full((180, 320, 3), 255, np.uint8))] == [""] * 5


def occupied(seen):
    """一秒四张图，一个字是一张：g 拿着枪，k 拿着刀，s 哪样都不亮，. 看不出来"""
    left, hand = [25 if x == "g" else None for x in seen], [{"k": "knife", "s": "busy"}.get(x, "") for x in seen]
    return ability.occupied(np.arange(len(seen)) / 4, left, hand)


def test_when_his_hands_are_full():
    """下包、拆包、举着技能：从枪收起来，到又拿出来"""
    assert occupied("gggg" "ssss" "gggg") == occupied("kkkk" "ssss" "kkkk") == occupied("gggg" "s..s" "gggg") == [[.75, 2.0]]
    assert occupied("gggg" "ss" "gggg") == occupied("gggg" "s" "gggg" "s" "gggg") == []                    # 一闪而过的
    assert occupied("gggg" "ssss" "........" "gggg") == [[.75, 4.0]]                                       # 那一列收起来了，手上还在忙
    assert occupied("gggg" "ssss" + "." * 40 + "gggg") == [[.75, 5.75]]                                    # 一直看不出来的，不一直算
    assert occupied("ssss" + "." * 14 + "ssss" "gg") == [[-.25, 5.5]]
    assert occupied("ssss" + "." * 18 + "ssss" "gg") == [[-.25, 4.75], [5.25, 6.5]]
    assert occupied("gggg" "ssss") == [[.75, 1.75]] and occupied("gggg") == occupied("") == []             # 录像停在这里


def casting(*used, left=(), covered=(), unknown=(), seconds=30, after=0.0, have=(1, 1, 1, 1), half=(), knife=(), busy=()):
    """一秒四张图，四个技能都是满的。used: [(第几个, 什么时候放出去)]，放完还剩 after，刚放的那几张图里是 half；
    left: 没拿着枪的几段；covered: 打开计分板、几条都不见了的几段；unknown: 看不出来的几段；
    knife、busy: 右边那一列武器看得到的几段，是拿着刀，还是手上在忙别的"""
    t = np.arange(seconds * 4) / 4
    within = lambda x, spans: any(a <= x < b for a, b in spans)
    bars = [[None] * 4 if within(x, unknown) else [0.0] * 4 if within(x, covered) else [float(h) for h in have] for x in t]
    for n, u in used:
        for i in np.where(t >= u)[0]:
            if bars[i][n]:
                bars[i][n] = float(([*half] + [after] * len(t))[int((t[i] - u) * 4)])
    hand = ["knife" if within(x, knife) else "busy" if within(x, busy) else "" for x in t]
    return ability.casting(t, bars, [None if within(x, left) else 25 for x in t], hand)


def test_when_he_is_using_an_ability():
    """从手抬起来，到放完、手收回去"""
    assert casting() == []
    assert casting((1, 10.0)) == [[9.25, 11.5]] and casting((1, 10.0), (3, 20.0)) == [[9.25, 11.5], [19.25, 21.5]]
    assert casting((1, 10.0), after=.67) == [[9.25, 11.5]]                   # 有三格的，用掉一格
    assert casting((1, 10.0), after=.9) == []
    assert casting((0, 10.0), left=[(8.0, 11.0)]) == [[7.75, 11.5]]          # 先拿在手上瞄准，枪早就收起来了
    assert casting((0, 10.0), left=[(1.0, 11.0)]) == [[4.0, 11.5]]           # 之前一直拿着刀的，最多往前 6 秒
    assert casting((0, 10.0), left=[(8.0, 9.5)]) == [[9.25, 11.5]]           # 那时已经又拿着枪了


def test_running_with_the_knife_is_not_using_an_ability():
    """拿着刀跑过来才放的，从换成技能算起，跑的那几秒不算"""
    assert casting((0, 10.0), left=[(1.0, 11.0)], knife=[(1.0, 8.5)]) == [[8.25, 11.5]]
    assert casting((0, 10.0), left=[(1.0, 11.0)], knife=[(1.0, 3.0)], busy=[(8.5, 11.0)]) == [[8.25, 11.5]]      # 中间那一列收起来过
    assert casting((0, 10.0), left=[(1.0, 11.0)], knife=[(1.0, 9.75)]) == [[9.25, 11.5]]


def test_the_bar_goes_down_in_two_steps():
    """正在变灰的那一两张图里只灰了一半、看着忽高忽低，或者很快用掉了两格：只算一次"""
    for x in (.15, .25, .3, .5, .8, .9):
        assert casting((1, 10.0), half=(x,)) == [[9.25, 11.75]]
    assert casting((1, 10.0), half=(.5, .5)) == casting((1, 10.0), half=(.8, .2)) == [[9.25, 12.0]]
    assert casting((1, 10.0), half=(.5, .5, .5)) == [[9.25, 11.5], [10.0, 12.25]]                 # 隔得久的算两次
    assert casting((1, 10.0), half=(0, .5)) == casting((1, 10.0), half=(.1, .3)) == [[9.25, 12.0]]
    assert casting((1, 10.0), half=(.1, .5, .3)) == []                                           # 一直这样的看不准


def test_the_scoreboard_is_not_an_ability():
    """几条一起不见，或者只不见了一会儿的，不是放出去了"""
    assert casting(covered=[(10.0, 14.0)]) == casting(covered=[(10.0, 10.5)]) == []
    assert casting((2, 10.0), covered=[(20.0, 24.0)]) == [[9.25, 11.5]]
    for n in (1.0, 1.5, 2.0, 3.0):
        assert casting(covered=[(10.0, 10 + n)], have=(1, 0, 0, 0)) == []    # 只剩一个技能的，过一会儿又绿了
    assert casting((0, 10.0), covered=[(16.0, 18.0)], have=(1, 0, 0, 0)) == [[9.25, 11.5]]
    assert casting((1, 10.0), (2, 10.25)) == []                              # 计分板慢慢盖上来，几条差了一张图
    t, bars = np.arange(40) / 4, [[1.0] * 4 for _ in range(40)]
    for i in (20, 21, 22):
        bars[i][1] = 0.0                                                     # 只有一条灰了一下，又绿了
    assert ability.casting(t, bars, [25] * 40, [""] * 40) == []
    for i in range(40):
        bars[i][1] = (1.0, .55)[i % 2] if i < 20 else .1                     # 后面的景物忽绿忽灰，看不准
    assert ability.casting(t, bars, [25] * 40, [""] * 40) == []


def test_an_ability_that_was_hard_to_see():
    assert casting((1, 10.0), unknown=[(9.5, 10.25)]) == [[9.5, 11.75]]      # 有几张看不出来的，跳过去
    assert casting((1, 10.0), unknown=[(8.5, 10.25)]) == []                  # 隔得太久，不知道是什么时候放的
    assert casting((1, 29.75)) == casting((1, .25)) == []                    # 录像刚开始、快结束，看不准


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
    ends = [kept(dict(x, until=[c + 6.5 for c in x["changes"]]))[-1][1] for x in (
        dict(r, changes=[23.5], won=[23.5]),                  # 死了以后队友赢下来了：不等
        dict(r, held=[], deaths=[18.0], changes=[20.5], won=[20.5]), dict(r, held=[], deaths=[18.0], changes=[20.5]),
        clutch, dict(clutch, changes=[38.0]),                 # 残局多等一会儿，这里等到录像结束；再久就不等了
        dict(clutch, deaths=[20.0]))]                         # 残局里自己死了，也不等
    assert np.abs(np.array(ends) - (24.5, 24.0, 21.5, 27.0, 23.0, 23.5)).max() < .6  # 刚杀完就赢了的才留到赢
