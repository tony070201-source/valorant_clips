# -*- coding: utf-8 -*-
"""没改过名的录像里，哪些算高光。"""
from clipper import files, pick
from clipper.killfeed import Kill
from clipper.moves import Move

CONF = dict(files.DEFAULTS, flick_degrees=20)


def kill(t, gun="vandal", headshot=True, fired=5, degrees=2.0, speed=20.0, number=0):
    k = Kill(t, number=number, gun=gun, headshot=headshot)
    k.move = Move(t - .1, fired, degrees, .1, speed)
    return k


def kinds(kills, conf=CONF, changes=(), named=False, name="Valorant 2026.01.01 - 10.00.00.01.DVR"):
    return [s.kind for s in pick.scenes(name, named, kills, list(changes), conf)]


def test_three_kills_in_a_round():
    a = [kill(10), kill(20), kill(30, number=3)]
    assert kinds(a) == ["3k"] and kinds(a[:2]) == []


def test_three_kills_can_be_required_to_be_quick():
    a = [kill(10), kill(40), kill(44, number=3), kill(48, number=4)]
    assert kinds(a, dict(CONF, many_seconds=10)) == ["4k"]
    assert kinds(a, dict(CONF, many_seconds=5)) == []
    b = [kill(10, fired=1), kill(40), kill(44, number=3)]      # 不够快，但里面有一枪爆头
    assert kinds(b, dict(CONF, many_seconds=10)) == ["1tap"]


def test_one_tap_is_one_bullet_and_a_headshot():
    assert kinds([kill(10, fired=1)]) == ["1tap"]
    assert kinds([kill(10, fired=2)]) == []
    assert kinds([kill(10, fired=0)]) == []                    # 看不清开了几枪，不乱算
    assert kinds([kill(10, fired=1, headshot=False)]) == []
    for gun in ("operator", "outlaw", "bucky", "knife", ""):
        assert kinds([kill(10, fired=1, gun=gun)]) == []
    assert kinds([kill(10, fired=1)], dict(CONF, one_tap=False)) == []


def test_sniper_kills_only_when_asked_for():
    a = [kill(10, gun="operator", headshot=False, fired=1), kill(20, gun="marshal", fired=2)]
    assert kinds(a) == [] and kinds(a, dict(CONF, snipe=True)) == ["snipe"]
    a[1].move = None                                             # 看不清开了几枪
    assert kinds(a, dict(CONF, snipe=True)) == ["snipe", "snipe"]


def test_a_flick_is_far_fast_and_not_a_spray():
    assert kinds([kill(10, degrees=35, speed=400, fired=1)]) == ["flick"]
    assert kinds([kill(10, gun="operator", headshot=False, degrees=35, speed=400, fired=1)]) == ["flick"]
    assert kinds([kill(10, degrees=35, speed=400, fired=2)]) == ["flick"]
    assert kinds([kill(10, degrees=35, speed=100, fired=2)]) == []
    assert kinds([kill(10, degrees=12, speed=400, fired=2)]) == []
    assert kinds([kill(10, degrees=35, speed=400, fired=9)]) == []
    assert kinds([kill(10, degrees=35, speed=400, fired=0)]) == []
    small = [kill(10, degrees=12, speed=150, fired=2)]           # 想要小一点的也算，速度的要求跟着变
    assert kinds(small) == [] and kinds(small, dict(CONF, flick_degrees=10)) == ["flick"]


def test_several_scenes_in_one_recording():
    a = [kill(10, fired=1), kill(50), kill(55), kill(60, number=3), kill(120, degrees=40, speed=500, fired=1)]
    found = pick.scenes("Valorant 2026.01.01 - 10.00.00.01.DVR", False, a, [30.0, 90.0], CONF)
    assert [(s.kind, s.short) for s in found] == [("1tap", True), ("3k", False), ("flick", True)]
    assert pick.label(found) == "3k + 1tap + flick"


def test_a_named_recording_follows_its_name():
    a = [kill(10), kill(20), kill(30, number=3), kill(100, fired=1)]
    assert kinds(a, named=True, name="Valorant 2026.01.01 jett 3k") == ["3k"]
    assert kinds(a, named=True, name="Valorant 2026.01.01 jett 1tap") == ["1k"]       # 最后有击杀的那一回合


def test_what_was_not_recorded_is_not_a_scene():
    k = kill(0, fired=1)
    k.early = True
    assert kinds([k]) == []
