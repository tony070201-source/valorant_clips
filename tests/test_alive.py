# -*- coding: utf-8 -*-
"""数顶上的头像：打死他之前两边各还活着几个。"""
import numpy as np
import pytest

import fake
from clipper import alive


def screen(mine, theirs, size=(1920, 1080), back=None, light=1.0, seed=0):
    """整屏缩成 480 x 270 的样子。back 是背景，不给就用杂色方块；light 是整体多亮"""
    w, h = size
    top = fake.heads(mine, theirs, w, h)
    if back is None:
        rng = np.random.default_rng(seed)
        back = np.kron(rng.integers(40, 170, (h // 40 + 1, w // 40 + 1, 1)), np.ones((40, 40, 3)))[:h, :w]
    a = np.array(back, float)
    at = a[:len(top)]
    at += (top[..., :3] - at) * top[..., 3:] / 255
    a = a[:h // 270 * 270, :w // 480 * 480] * light
    return a.reshape(270, a.shape[0] // 270, 480, a.shape[1] // 480, 3).mean((1, 3)).astype(np.uint8)


def count(mine, theirs, size=(1920, 1080), **how):
    pictures = [screen(mine, theirs, size, seed=s, **how) for s in range(6)]      # 背景一直在动
    return alive.count(pictures, dict(w=size[0], h=size[1]))


@pytest.mark.parametrize("mine", [1, 2, 3, 4, 5])
def test_counts_both_sides(mine):
    assert [count(mine, n) for n in range(6)] == [(mine, n) for n in range(6)]


def test_a_screen_that_is_not_as_wide():
    """16:10 的屏幕，界面在小图里会宽一些"""
    assert count(2, 4, (1920, 1200)) == (2, 4)


def test_dark_and_bright_scenes():
    sky = np.full((1080, 1920, 3), (170.0, 200, 235))
    assert count(1, 3, light=.6) == (1, 3)
    assert count(4, 5, back=sky) == (4, 5)


def test_the_rim_of_a_scope_is_nobody():
    """狙击镜的边框正好从旁边那一格斜着穿过去"""
    y, x = np.mgrid[:1080, :1920]
    far = np.hypot(x - 960, y - 540)
    rim = np.where(far > 520, 5.0, 150.0)[..., None] * np.array([1, .8, .6])
    rim[(far > 505) & (far < 520)] = 210
    assert count(1, 1, back=rim) == (1, 1)
    assert count(1, 2, back=rim) == (1, 2)


def test_a_health_bar_settles_the_unclear_ones():
    """光看上面分不清是头像还是背景，下面有血条的才是人"""
    cell = np.full((18, 13, 3), 90.0)
    cell[1:12, 1:12] += np.random.default_rng(1).uniform(-18, 18, (11, 11, 1))
    bar = cell.copy()
    bar[14:16, 1:12] = 230
    assert abs(alive.likely(cell)) < 1.5 and alive.likely(bar) > alive.likely(cell) + 2


def test_no_faces_at_all():
    assert count(0, 0) is None and alive.count([], dict(w=1920, h=1080)) is None


def test_the_killer_himself_is_always_alive():
    """自己的头像那里太亮、看不清，也至少有一个"""
    assert count(0, 2) == (1, 2)
