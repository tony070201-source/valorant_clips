# -*- coding: utf-8 -*-
"""读比分：是几比几，每一回合什么时候结束、谁赢的。"""
import numpy as np
import pytest

import fake
from clipper import highlights, scan, score

rng = np.random.default_rng(3)


def bar(mine, theirs, shift=(0, 0), noise=12.0, cover=None):
    """比分那一块，360 x 44：半透明的底，两边各一个数字。cover 是把哪一边盖住"""
    a = 70 + rng.normal(0, noise, (44, 360, 3))
    for side, (n, left) in enumerate(((mine, 26), (theirs, 300))):
        if side == cover:
            a[:, left:left + 36] = 235 + rng.normal(0, noise, (44, 36, 3))
        elif n is not None:
            big = np.roll(score.number(n), shift, (0, 1))[..., None]
            a[8:40, left:left + 36] += (255 - a[8:40, left:left + 36]) * big
    return np.clip(a, 0, 255).astype(np.uint8)


def test_reads_every_number():
    pairs = [(n, (7 * n + 3) % 100) for n in range(100)]
    d = [score.digits(bar(*p, shift=(int(rng.integers(-2, 3)), int(rng.integers(-1, 2))))) for p in pairs]
    assert list(zip(score.read([x[0] for x in d]), score.read([x[1] for x in d]))) == pairs


def test_says_nothing_when_it_cannot_be_read():
    d = [score.digits(bar(5, 12, cover=0)), score.digits(bar(None, 12)), score.digits(np.zeros((44, 360, 3), np.uint8)),
         score.digits(rng.integers(0, 255, (44, 360, 3)).astype(np.uint8))]
    assert list(score.read([x[0] for x in d])) == [-1] * 4
    assert list(score.read([x[1] for x in d])) == [12, 12, -1, -1]
    line, faint = np.zeros((32, 36)), score.number(4) * 3
    line[:, 16:19] = 200                                       # 一条竖线，有点像 1；几乎看不见的数字，可能是压缩留下的
    assert list(score.read([line, faint, faint * 60])) == [-1, -1, 4]


def played(*states, step=.5):
    """[(几秒, 自己, 对方, 盖住哪一边)] 依次出现，每 step 秒一张。返回 round_ends"""
    ts, shown = [], []
    for seconds, mine, theirs, *cover in states:
        for _ in range(int(seconds / step)):
            ts.append(len(ts) * step)
            shown.append(score.digits(bar(mine, theirs, cover=cover[0] if cover else None)))
    return score.round_ends(np.array(ts), shown, *score.both(shown))


def test_when_a_round_ends_and_who_won():
    assert played((20, 4, 7), (40, 5, 7), (30, 5, 8)) == ([20.0, 60.0], [20.0])
    assert played((20, 12, 9), (10, 13, 9)) == ([20.0], [20.0])                    # 赢下整场，12 和 13 很像


def test_a_covered_number_is_no_end_of_a_round():
    assert played((20, 4, 7), (8, 4, 7, 1), (20, 4, 7)) == ([], [])                # 闪光弹盖住了，后来还是 4 比 7
    assert played((20, 4, 7), (4, 4, 7, 0), (20, 5, 7)) == ([24.0], [24.0])        # 盖住的时候变的，看得见才知道
    assert played((20, 4, 7), (1, 5, 7), (20, 4, 7)) == ([], [])                   # 只有一两张读错
    assert played((20, 4, 7), (6, 9, 7), (20, 4, 7), (20, 5, 7)) == ([46.0], [46.0])        # 在看别的画面，不是一分一分加上去的
    assert played((20, 4, 7), (20, 5, 7), (4, 4, 7), (20, 5, 7)) == ([20.0], [20.0])        # 到过 5 了，不会再到一次


@pytest.mark.parametrize("states, won", [([(20, None, None), (20, None, None)], None), ([(4, 3, 1)], None)])
def test_modes_without_rounds(states, won):
    assert played(*states)[1] is won


def test_a_recording_with_two_rounds(tmp_path, place):
    """第一回合赢了，第二回合输了：两回合各一个残局，都只打死一个，只有赢了的那个算"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.07 - 10.00.00.01.mp4"), 44, [8.0, 30.0], gun="vandal",
                       scores=[(0, 6, 2), (9, 7, 2), (36, 7, 3)], alive=[(0, 1, 1), (26, 1, 2)])
    r, _ = scan.load(p, place.store, place.work)
    assert [round(t) for t in r["changes"]] == [9, 36] and [round(t) for t in r["won"]] == [9]
    assert [[s.kind for s in c.found] for c in highlights.plan(r, False, place.conf)[0]] == [["1v1"]]
