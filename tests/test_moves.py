# -*- coding: utf-8 -*-
"""怎么打的：子弹数、开了几枪、镜头甩了多少度。"""
import numpy as np
import pytest

import fake
from clipper import moves

def view(yaw, pitch=0.0, h=270):
    """站在一个贴满杂色方块的圆筒里，朝 yaw、pitch（度）看出去的画面，加上不会动的小地图和手里的枪。
    竖直方向的视角是固定的，屏幕比 16:9 方的时候左右看到的少一些"""
    w = 480
    wall = np.random.default_rng(4).integers(20, 230, (60, 180))      # 每 2 度一块
    f = h * 8 / 9 / np.tan(np.radians(moves.FOV / 2))
    x, y = np.meshgrid(np.arange(w) - w / 2 + .5, np.arange(h) - h / 2 + .5)
    p = np.radians(pitch)
    up, front = y * np.cos(p) + f * np.sin(p), f * np.cos(p) - y * np.sin(p)
    a, b = np.degrees(np.arctan2(x, front)) + yaw, np.degrees(np.arctan2(up, np.hypot(x, front)))
    img = wall[np.clip(((b + 60) / 2).astype(int), 0, 59), (a / 2).astype(int) % 180]
    img[5:100, 5:105] = 90                                    # 小地图
    img[170:, 300:420] = 60                                   # 枪
    return np.repeat(img[..., None], 3, 2).astype(np.uint8)


@pytest.mark.parametrize("yaw, pitch", [(0, 0), (.5, 0), (3, 0), (-8, 1), (15, -2), (0, -3)])
def test_measures_how_far_the_view_turned(yaw, pitch):
    got = moves.turns([view(10), view(10 + yaw, pitch)])[0]
    assert abs(got[0] - yaw) < .35 and abs(got[1] - pitch) < .35


def test_works_on_a_16_to_10_screen_too():
    assert moves.turns([view(10, h=300), view(18, h=300)])[0] == pytest.approx([8, 0], abs=.2)


def test_a_flash_does_not_hide_the_turn():
    """开枪的火光、闪光弹：亮度变了很多，转了多少还是量得出来"""
    y, x = np.mgrid[:270, :480]
    glow = 250 * np.exp(-((x - 250) ** 2 + (y - 130) ** 2) / 90 ** 2)[..., None]
    lit = np.clip(view(16) * .5 + glow, 0, 255).astype(np.uint8)
    assert moves.turns([view(10), lit])[0] == pytest.approx([6, 0], abs=.3)


@pytest.mark.parametrize("n", [0, 1, 2, 5, 7, 8, 10, 11, 12, 21, 24, 25, 30])
def test_reads_the_ammo(n):
    assert moves.bullets(fake.ammo(n).astype(np.uint8)) == n


def test_nothing_to_read_with_a_knife_in_hand():
    assert moves.bullets(np.full((60, 160, 3), 90, np.uint8)) is None


T = np.arange(60) / 60


def seen(*runs):
    """seen((25, 10), (24, 6)): 10 张图上是 25，接着 6 张是 24，之后一直是最后那个数"""
    out = [n for n, times in runs for _ in range(times)]
    return out + out[-1:] * (60 - len(out))


def test_every_bullet_less_is_a_shot():
    assert moves.shots(T, seen((25, 10), (24, 6), (23, 9))) == [(T[9], T[10]), (T[15], T[16])]
    assert moves.shots(T, seen((25, 10), (7, 1), (25, 9))) == []        # 只有一张读错，不算
    assert moves.shots(T, seen((5, 10), (25, 9))) == []                 # 换弹
    assert moves.shots(T, seen((30, 10), (12, 9))) == []                # 换了一把枪
    gap = moves.shots(T, seen((25, 10), (None, 5), (23, 9)))            # 没看清的时候开了两枪
    assert np.allclose(gap, [(T[9], T[12]), (T[12], T[15])])


def test_a_covered_digit_is_not_a_shot():
    """枪身上的花纹盖住十位，25 看成 5"""
    assert moves.shots(T, seen((25, 10), (5, 10), (25, 9))) == []
    assert moves.shots(T, seen((25, 10), (5, 10), (24, 9))) == [(T[19], T[20])]
    assert moves.shots(T, seen((25, 10), (5, 10), (4, 10), (24, 9))) == [(T[19], T[20])]
    assert moves.shots(T, seen((10, 10), (9, 9))) == [(T[9], T[10])]


def test_when_he_was_shooting():
    """整段录像里的开枪：一秒四张图，子弹数少了就是在开枪"""
    t = np.arange(40) / 4
    assert moves.firing(t, seen((25, 4), (22, 1), (18, 1), (17, 30))) == [[.75, 1.5]]
    assert moves.firing(t, seen((25, 4), (24, 4), (23, 30))) == [[.75, 1.0], [1.75, 2.0]]
    assert moves.firing(t, seen((25, 4), (23, 1), (25, 30))) == []                           # 只有一张读错
    assert moves.firing(t, seen((3, 4), (25, 30))) == [] and moves.firing(t, seen((25, 4), (12, 30))) == []        # 换弹、换枪
    assert moves.firing(t, seen((25, 4), (5, 6), (4, 6), (24, 30))) == [[2.25, 2.5]]         # 十位被盖住，25 看成 5
    assert moves.firing(t, seen((25, 4), (4, 6), (24, 30))) == [[.75, 1.0]]
    assert moves.firing(t, seen((25, 4), (None, 1), (23, 30))) == [[.75, 1.25]]              # 有一张没看清
    assert moves.firing(t, seen((5, 4), (None, 20), (4, 1), (3, 9))) == [[.75, 1.75], [6.0, 6.25]]       # 开完枪就切了刀
    assert moves.firing(t, [None] * 40) == moves.firing([], []) == []


def frames(*shots):
    return [(t - 1 / 60, t) for t in shots]


def test_which_shot_was_deadly():
    assert moves.deadly(frames(1.0, 5.0), 5.12) == (5.0, 1, 5.0)        # 前面那枪隔了很久，不算连着
    assert moves.deadly(frames(4.7, 4.8, 4.9, 5.0), 5.12) == (5.0, 4, 4.7)
    assert moves.deadly(frames(4.8, 4.9, 5.0), 5.02) == (4.9, 2, 4.8)   # 打中到出现提示要一小会儿
    assert moves.deadly(frames(5.0), 5.0) == (5.0, 1, 5.0)              # 偶尔几乎同时出现
    assert moves.deadly(frames(1.0), 5.12) is None and moves.deadly([], 5.0) is None
    assert moves.deadly([(4.7, 5.3)], 5.12) == (5.0, 1, 5.0)            # 那一阵没看清，取最说得通的时间


def test_one_bullet_right_before_the_counter_disappears():
    """开完枪马上冲刺或者切刀，子弹数还没变就不见了"""
    assert moves.hidden(T, seen((25, 30), (None, 9)), .6) == pytest.approx(T[27], abs=.04)
    assert moves.hidden(T, seen((25, 20), (24, 10), (None, 9)), .6) is None      # 之前开过枪
    assert moves.hidden(T, seen((25, 30), (None, 9)), .98) is None               # 不见太久了
    assert moves.hidden(T, seen((25, 9)), .6) is None                            # 一直都在
    assert moves.hidden(T, seen((None, 9)), .6) is None


def turning(per_frame):
    """每一帧转了几度，最后一帧开枪。返回 swing 的参数"""
    d = np.zeros((len(per_frame), 2))
    d[:, 0] = per_frame
    t = np.arange(1, len(per_frame) + 1) / 60
    return t, d, t[-1]


def test_a_flick():
    deg, sec, speed = moves.swing(*turning([0] * 30 + [4, 8, 8, 8, 4] + [0, 0, 6]))
    assert deg == pytest.approx(32, abs=.1)                             # 开枪那一帧的 6 度是后坐力，不算
    assert sec < .12 and speed == pytest.approx(480, abs=1)


def test_a_short_pause_before_the_shot_still_counts():
    assert moves.swing(*turning([0] * 20 + [10, 10, 10] + [0] * 8 + [0]))[0] == pytest.approx(30, abs=.1)


def test_holding_still_is_not_a_flick():
    assert moves.swing(*turning([0.01] * 40)) == (0.0, 0.0, 0.0)
    slow = moves.swing(*turning([.6] * 40))                             # 慢慢扫过去：角度不小，但不快
    assert slow[2] < 50
