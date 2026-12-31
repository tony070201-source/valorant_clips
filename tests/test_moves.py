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


def spare(m, light=None, dim=1.0):
    """备弹数是 m。light：后面有一条很亮的东西，斜着从第几列开始；dim：没那么亮"""
    a = fake.gun(25, m) * dim
    if light is not None:
        for y in range(60):
            a[y, max(light + y // 4, 0):max(light + y // 4 + 4, 0)] = 250
    return moves.spare(np.clip(a + np.random.default_rng(m).normal(0, 8, a.shape), 0, 255).astype(np.uint8))


@pytest.mark.parametrize("m, other", [(50, 60), (60, 50), (50, 5), (5, 50), (36, 30), (24, 21), (10, 6), (0, 8), (75, 25), (100, 10)])
def test_another_gun_has_other_spare_bullets(m, other):
    assert moves.same_gun([spare(m)], [spare(m)]) and not moves.same_gun([spare(m)], [spare(other)])
    assert moves.same_gun([spare(m)], [spare(m, dim=.88)]) and not moves.same_gun([spare(m)], [spare(other, dim=.88)])


def test_something_bright_behind_the_spare_bullets():
    """亮的东西会动，数字不动：多看几张就分得出来"""
    before, after = [spare(50, 118), spare(50, 108)], [spare(50, 104), spare(50, 126)]
    assert not moves.same_gun(before[:1], after[:1]) and moves.same_gun(before, after)
    assert not moves.same_gun(before, [spare(60, 104), spare(60, 126)])
    light = (118, 108, 118, 118, 104, 126, 126, 126)
    assert moves.firing(np.arange(8) / 4, [25] * 4 + [23] * 4, [spare(50, x) for x in light]) == [[.75, 1.0]]


def test_several_guns_one_after_another():
    """换来换去的几把枪，数字叠在一起什么都不剩：两边都不剩，不等于是同一把。本来就没有备弹的才是"""
    assert not moves.same_gun([spare(4), spare(7), spare(1)], [spare(6), spare(1), spare(7)])
    assert not moves.same_gun([spare(1), spare(40)], [spare(4), spare(12)])
    assert moves.same_gun([spare(4), spare(7)], [spare(4), spare(1)])
    assert moves.same_gun([np.zeros((17, 22))] * 2, [np.zeros((17, 22))] * 2)


def firing(*runs, what=moves.firing):
    """一秒四张图。runs: (枪里几发, 几张图, 备弹几发)，备弹不写就是 50"""
    left = [(n, m[0] if m else 50) for n, times, *m in runs for _ in range(times)]
    return what(np.arange(len(left)) / 4, [n for n, _ in left], [spare(m) for _, m in left])


def test_when_he_was_shooting():
    """整段录像里的开枪：一秒四张图，子弹数少了就是在开枪"""
    assert firing((25, 4), (22, 1), (18, 1), (17, 9)) == [[.75, 1.5]]
    assert firing((25, 4), (24, 4), (23, 9)) == [[.75, 1.0], [1.75, 2.0]]
    assert firing((25, 4), (23, 1), (25, 9)) == []                                   # 只有一张读错
    assert firing((25, 4), (19, 9)) == [[.75, 1.0]]                                  # 最快的枪，两张图之间正好多打一两发
    assert firing((3, 4), (25, 9)) == firing((25, 4), (18, 9)) == []                 # 换弹；少得太快，也是换了枪
    assert firing((25, 4), (None, 1), (23, 9)) == [[.75, 1.25]]                      # 有一张没看清
    assert firing((5, 4), (None, 20), (4, 1), (3, 9)) == [[.75, 1.75], [6.0, 6.25]]  # 开完枪就切了刀
    assert firing((45, 4), (None, 20), (12, 9)) == []                                # 刚看不到的那一秒里打不了这么多发
    assert moves.firing([], [], []) == firing((None, 40)) == []


def test_when_he_reloads():
    """子弹多了、备弹少了：从手伸过去，到枪又端好"""
    def reloads(*runs):
        return firing(*runs, what=moves.reloads)
    assert reloads((5, 12, 50), (25, 9, 30)) == [[1.25, 3.5]]
    assert reloads((3, 12, 10), (4, 4, 9), (5, 9, 8)) == [[1.25, 3.5], [2.25, 4.5]]              # 一发一发往里塞的
    assert reloads((25, 12), (5, 6), (24, 9)) == reloads((25, 12), (7, 1), (25, 9)) == []        # 十位挡住了又露出来；看错了一张
    assert reloads((25, 12), (20, 9)) == reloads((25, 12, 50), (12, 9, 36)) == []                # 开枪；换了一把子弹少的
    assert reloads((5, 12, 50), (None, 6), (25, 9, 30)) == [] and moves.reloads([], [], []) == []        # 隔了很久，不知道是什么时候换的


def test_the_first_digit_is_covered():
    """十位被枪身上的花纹盖住，25 看成 5：盖着的时候、露出来的时候开的枪都要认得出"""
    assert firing((25, 4), (5, 6), (4, 6), (24, 9)) == [[2.25, 2.5]]
    assert firing((25, 4), (4, 6), (24, 9)) == [[.75, 1.0]]
    assert firing((25, 4), (5, 4), (23, 4), (21, 9)) == [[1.75, 2.0], [2.75, 3.0]]
    assert firing((21, 4), (9, 4), (18, 9)) == [[.75, 1.0], [1.75, 2.0]]


@pytest.mark.parametrize("n, m, k, spare", [(30, 60, 25, 50), (12, 36, 9, 50), (25, 50, 2, 6), (30, 60, 5, 10), (9, 36, 5, 0)])
def test_another_gun_is_not_a_shot(n, m, k, spare):
    """换一把枪，子弹数也会变少，可是备弹数也变了。隔几秒才拿出来的也一样；换完再开的枪还是认得出"""
    assert firing((n, 4, m), (k, 9, spare)) == firing((n, 4, m), (None, 9), (k, 9, spare)) == []
    assert firing((n, 4, m), (k, 4, spare), (k - 1, 9, spare)) == [[1.75, 2.0]]
    assert firing((n, 4, m), (k, 1, spare), (k - 1, 9, spare)) == [[1.0, 1.25]]              # 一拿出来就开的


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
