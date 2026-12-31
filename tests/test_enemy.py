# -*- coding: utf-8 -*-
"""狙击枪的击杀：敌人什么时候露头、跑多快、准星追了多远、之前有没有被闪。

场景是现画的：灰色的杂色墙，一个有红色轮廓的方块人，左边一堵墙可以挡住他。"""
import numpy as np
import pytest

from clipper import enemy, moves, reader

F = enemy.FOCAL
FPS = 60


def look(x, y, yaw, pitch, foe=None, wall=-90.0, thing=None):
    """朝 yaw、pitch（度）看出去，画面上 (x, y) 这些点是什么颜色。foe: (在哪儿, 多宽, 多高)；wall 往左都是墙；
    thing: 墙上的一块颜色 (左右、上下在哪儿, 一半多宽, 一半多高, 什么颜色)"""
    a, b = np.degrees(np.arctan(x / F)) + yaw, np.degrees(np.arctan(y / F)) + pitch
    blocks = np.random.default_rng(4).integers(60, 200, (60, 180))
    v = blocks[np.clip(((b + 60) / 2).astype(int), 0, 59), (a / 2).astype(int) % 180]
    out = np.repeat(v[..., None], 3, -1).astype(np.uint8)
    if thing:
        out[(np.abs(a - thing[0]) < thing[2]) & (np.abs(b - thing[1]) < thing[3])] = thing[4]
    if foe:
        at, w, h = foe
        dx, dy = np.abs(a - at) - w / 2, np.abs(b) - h / 2
        body = (dx < 0) & (dy < 0) & (a > wall)
        out[body] = 110, 110, 130
        out[body & (np.maximum(dx, dy) > -.7)] = 240, 50, 40
    return out


def picture(yaw=0.0, pitch=0.0, scope=True, ring=(20, 20, 20), dot=False, cover=None, **more):
    """一张拼图（reader.KILL 的样子）。dot 是狙击镜中间的红点，cover 是盖住整个屏幕的颜色"""
    parts = {}
    for name, step, w, h in (("full", 1.0, 480, 270), ("aim", .25, 240, 240)):
        x, y = np.meshgrid((np.arange(w) - w / 2 + .5) * step, (np.arange(h) - h / 2 + .5) * step)
        img = look(x, y, yaw, pitch, **more)
        if scope:
            img[np.hypot(x, y) > 152] = ring
            line = (np.abs(x) < .4) | (np.abs(y) < .4)
            img[line] = (img[line] * (.3 if name == "aim" else .8)).astype(np.uint8)
        if dot:
            img[(np.abs(x) < .8) & (np.abs(y) < .8)] = 255, 20, 20
        if cover is not None:
            img[:] = cover(x)[..., None] if callable(cover) else cover
        parts[name] = img
    out = np.zeros((reader.KILL[1], reader.KILL[0], 3), np.uint8)
    for name, img in parts.items():
        reader.part(out, reader.KILL, name)[:] = img
    return out


def film(draw, seconds=1.2):
    """draw(t) 画出 t 秒时的样子。返回 (时间, 拼图)"""
    times = np.arange(int(seconds * FPS)) / FPS
    return times, [draw(t) for t in times]


def test_somebody_walks_out_from_behind_a_wall():
    """0.5 秒时露头，每秒走 30 度，0.9 秒时走到准星上被打中；镜头没动"""
    foe = enemy.study(*film(lambda t: picture(foe=(30 * (t - .9), 5, 12), wall=-9.5)), .9)
    assert foe.seen == pytest.approx(.4, abs=.05) and foe.aimed < 1
    assert foe.speed == pytest.approx(30, abs=4) and foe.size == pytest.approx(5, abs=1) and foe.blind is None


def test_a_flick_to_somebody_who_stands_still():
    """0.5 秒时出现在右边 20 度，0.6 到 0.75 秒甩过去，0.8 秒开枪"""
    def draw(t):
        yaw = 20 * np.clip((t - .6) / .15, 0, 1)
        return picture(yaw=yaw, foe=(20, 5, 12) if t >= .5 else None)
    foe = enemy.study(*film(draw), .8)
    assert foe.seen == pytest.approx(.3, abs=.04) and foe.aimed == pytest.approx(20, abs=1) and foe.speed < 4


def test_he_stood_at_the_edge_of_the_scope_for_a_while():
    """他站着没动，我也没动镜头，过了半秒才甩过去：不能把他当成镜框上的东西"""
    def draw(t):
        yaw = 32 * np.clip((t - .7) / .07, 0, 1)
        return picture(yaw=yaw, foe=(32, 6, 14) if t >= .2 else None)
    foe = enemy.study(*film(draw), .85)
    assert foe.seen == pytest.approx(.65, abs=.04) and foe.aimed == pytest.approx(32, abs=3)


def test_a_jump_too_fast_to_measure():
    """有时候录像里前一张还在边上，后一张准星已经在他身上了"""
    draw = lambda t: picture(yaw=0 if t < .7 else 26, foe=(26, 7, 16) if t >= .5 else None)      # noqa: E731
    assert enemy.study(*film(draw), .8).seen == pytest.approx(.3, abs=.04)


def test_scoping_in_belongs_to_the_time_he_was_visible():
    """0.3 秒时出现，那时还没开镜，看起来小；开镜的时候枪挡住了他；0.6 秒开了镜"""
    def draw(t):
        size = (12, 30) if t >= .6 else (4.8, 12)
        return picture(scope=t >= .6, foe=(0,) + size if t >= .3 and not .45 < t < .6 else None)
    assert enemy.study(*film(draw), .9).seen == pytest.approx(.6, abs=.05)


def test_a_shot_through_the_wall():
    """镜子中间的红点不是人"""
    assert enemy.study(*film(lambda t: picture(foe=(0, 5, 12), wall=30, dot=True)), .9).seen == 0


@pytest.mark.parametrize("cover", [lambda x: 190 + x / 5, (229, 193, 165), (70, 20, 110)])
def test_a_flash_or_smoke_right_before(cover):
    """被闪成一片白，或者人在烟里（一个颜色）：0.6 秒以后才看得见"""
    draw = lambda t: picture(foe=(2, 5, 12), cover=cover if t < .6 else None)                    # noqa: E731
    foe = enemy.study(*film(draw), .9)
    assert foe.blind == pytest.approx(.3, abs=.04) and foe.seen == pytest.approx(.3, abs=.04)


@pytest.mark.parametrize("thing", [
    (-15, 0, 6.5, 8, (210, 40, 30)),             # 他从一面红墙后面走出来
    (-9, 0, .5, 6, (200, 120, 40)),              # 墙边有一条橙色的
    (12, 4, 5, .4, (210, 40, 30)),               # 远一点有一条细的红线
])
def test_red_things_on_the_map_are_not_him(thing):
    draw = lambda t: picture(foe=(30 * (t - .9), 5, 12), wall=-9.5, thing=thing)                # noqa: E731
    foe = enemy.study(*film(draw), .9)
    assert foe.seen == pytest.approx(.4, abs=.05) and foe.speed == pytest.approx(30, abs=4)


def test_walking_past_something_red():
    """地上一条长长的红线，他从前面走过去，轮廓和它连成一片"""
    line = -12, 4, 6, .5, (210, 40, 30)
    draw = lambda t: picture(foe=(30 * (t - .9), 5, 12), wall=-16.5, thing=line)                # noqa: E731
    foe = enemy.study(*film(draw), .9)
    assert foe.seen == pytest.approx(.65, abs=.06) and foe.speed == pytest.approx(30, abs=15)


def test_a_red_scope_is_not_him():
    def draw(t):
        return picture(yaw=-25 + 25 * np.clip((t - .3) / .5, 0, 1), ring=(230, 60, 40), foe=(0, 5, 12) if t >= .6 else None)
    assert enemy.study(*film(draw), .9).seen == pytest.approx(.3, abs=.05)


def test_where_he_was_one_picture_earlier():
    """镜头往右转了 10 度，现在正中间的，刚才在右边 10 度"""
    c = [enemy.CX, enemy.CY] * 2
    x, y = enemy.CX + F * np.tan(np.radians(10)), enemy.CY + F * np.tan(np.radians(4))
    assert enemy.moved(np.array(c, float), np.array([10.0, 4.0])) == pytest.approx([x, y, x, y])


def test_red_on_the_screen_that_belongs_to_nobody():
    """比分、小地图这些，还有没开镜时自己的枪"""
    full = np.full((4, 270, 480, 3), 90, np.uint8)
    full[:, 40:50, 25:27] = full[:, 170:180, 335:337] = full[:, 100:110, 205:207] = 230, 40, 40
    aim, still = np.full((4, 240, 240, 3), 90, np.uint8), np.zeros((3, 2))
    hip, scope = (enemy.reds(aim, full, np.full(4, s), still)[0][0] for s in (False, True))
    assert [m[y, x] for m in (hip, scope) for y, x in ((45, 25), (175, 335), (105, 205))] == \
        [False, False, True, False, True, True]


def test_the_rim_of_the_scope():
    """有的狙击镜边上有一圈红色。镜头转的时候它还停在原地，就不是人；人站着没动、镜头也没动的时候，不能弄错"""
    aim, full = np.full((35, 240, 240, 3), 90, np.uint8), np.full((35, 270, 480, 3), 90, np.uint8)
    rim, him, outside = (slice(125, 150), slice(80, 82)), (slice(125, 150), slice(110, 112)), (slice(125, 150), slice(58, 60))
    full[(slice(None),) + rim] = full[(slice(0, 31),) + him] = full[(slice(0, 35, 5),) + outside] = 230, 40, 40
    turned = np.zeros((34, 2))
    seen = lambda: [enemy.reds(aim, full, np.ones(35, bool), turned)[0][(0,) + p].all() for p in (rim, him, outside)]
    assert seen() == [False, True, False]                                    # 镜头没动：靠边的都不要
    turned[30:] = 8, 0
    assert seen() == [False, True, False]                                    # 站了半秒以后甩过去


def test_only_thin_red_lines_can_be_him():
    full, aim = np.full((2, 270, 480, 3), 90, np.uint8), np.full((2, 240, 240, 3), 90, np.uint8)
    full[:, 60:64, 160:200] = 230, 40, 40                                    # 一条线
    full[:, 180:200, 160:200] = full[:, 120:126, 150:156] = 230, 40, 40      # 一大块，一小块
    full[:, 60:64, 250:290] = 230, 140, 40                                   # 一条橙色的线
    lines, every = enemy.reds(aim, full, np.ones(2, bool), np.zeros((1, 2)))
    assert lines[0, 60:64, 160:200].all() and lines[0].sum() == 160
    assert every[0].sum() == 160 + 800 + 36 + 160


def test_the_ragged_edge_of_a_red_wall_is_not_him():
    """他走出来之前，那里有一面红墙，只剩下边上零碎的一些像线的东西"""
    masks = np.zeros((40, 270, 480), bool)
    masks[:, 120:151, [232, 248]] = masks[:, [120, 150], 232:249] = True
    masks[:20, ::2] = masks[19] = False
    every, still = masks.copy(), np.zeros((39, 2))
    dark, scope = np.zeros((40, 270, 480, 3), np.uint8), np.ones(40, bool)
    assert min(enemy.follow(masks, every, dark, still, scope, 40)) == 0
    every[:20, 100:170, 200:260] = True
    assert min(enemy.follow(masks, every, dark, still, scope, 40)) == 20


def test_the_scope_flickers():
    """开着镜，但有几张没认出来"""
    sc = np.array([0] * 10 + [1] * 10 + [0] * 5 + [1] * 10 + [0] * 8, bool)
    assert enemy.steady(sc, 40).tolist() == [False] * 10 + [True] * 30 + [False] * 3
    assert enemy.steady(sc, 43 + 14).tolist() == [False] * 10 + [True] * 25 + [False] * 8


def test_the_view_is_the_same_as_for_flicks():
    assert enemy.FOCAL == pytest.approx(270 * 8 / 9 / np.tan(np.radians(moves.FOV / 2)))
