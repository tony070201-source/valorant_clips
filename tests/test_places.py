# -*- coding: utf-8 -*-
"""残局里隔得久的两杀，中间是不是一直守在同一个地方：看小地图上面写的地名。"""
import numpy as np
import pytest

import fake
from clipper import places, reader, scan
from clipper.killfeed import Kill


def shown(name, ground=120):
    """画面上写着地名的那一块"""
    return (name[..., :3] * (name[..., 3:] / 255) + ground * (1 - name[..., 3:] / 255)).astype(np.uint8)


def test_the_name_of_a_place():
    a, b = places.strokes(shown(fake.sign(1))), places.strokes(shown(fake.sign(2), 60))
    assert a.sum() > 500 and b.sum() > 500
    noisy = np.clip(shown(fake.sign(1), 90).astype(int) + np.random.default_rng(0).integers(-20, 20, (34, 300, 1)), 0, 255).astype(np.uint8)
    noisy[:7, ::2] = 255                                                  # 上面几行是别的，不看
    noisy[9:29, 220:265] = 255, 255, 195                                  # 小地图上的东西，不是白的也不看
    noisy = places.strokes(noisy)
    assert noisy is not None and places.share([a] * 8 + [noisy] * 2) == 1.0 and places.share([a] * 8 + [b] * 2) == .8


def test_names_that_look_alike():
    """只差一个字母的（比如 A Site 和 B Site）是两个地方，多出来的几笔在哪一张上都一样；挪了一格、边上多一个小白点的，还是同一个"""
    def share(change, at=(slice(None), slice(None))):
        one = shown(fake.sign(1))
        other = np.roll(one, change, (0, 1)) if isinstance(change, tuple) else one.copy()
        if not isinstance(change, tuple):
            other[at] = change
        one, other = places.strokes(one), places.strokes(other)
        assert places.share([one] * 8 + [other] * 2) == places.share([other] * 8 + [one] * 2)
        return places.share([one] * 8 + [other] * 2)
    assert share(255, np.s_[12:16, 214:218]) == .8 and share(255, np.s_[12:15, 214:217]) == 1.0
    assert share((0, 1)) == share((0, -1)) == share((1, 0)) == share((-1, 0)) == 1.0 and share((0, 3)) == .8
    assert share(255, np.s_[9:29, 226:250]) == share(255, np.s_[30:31, 100:140]) == 1.0          # 右边隔得远的、下面的小地图，都不是地名
    short = shown(fake.sign(1))
    short[:, 140:] = 120
    line = short.copy()
    line[20, 160:290] = 255                                               # 一条细线比地名还长，可是笔画没有它多
    assert np.array_equal(places.strokes(line), places.strokes(short))


SMALL = dict(A="...##... ...##... ..####.. ..#..#.. .##..##. .##..##. .######. ##....## ##....## ##....##",
             B="######.. ##..###. ##...##. ##..###. ######.. ##..###. ##...##. ##...##. ##..###. ######..",
             C=".#####.. ###..##. ##...... ##...... ##...... ##...... ##...... ##...##. ###..##. .#####..",
             o="........ ........ ........ ..####.. .##..##. .#....#. .#....#. .#....#. .##..##. ..####..",
             y="........ ........ ........ .#....#. .#....#. .##..##. ..#..#.. ..#..#.. ..####.. ...##... ...#.... ..##.... .##.....")


def small(name):
    """小地图调得很小的时候写的地名：大写字母只有 10 行高"""
    img = np.full((34, 300, 3), 120, np.uint8)
    for i, letter in enumerate(name):
        for y, row in enumerate(SMALL[letter].split()):
            img[10 + y, [100 + 8 * i + x for x, c in enumerate(row) if c == "#"]] = 255
    return places.strokes(img)


def test_small_letters():
    """字越小，只差一个字母的差得越少：比的时候看字有多大，y 伸到下面去的那几行不算。
    斜着差一格的也不算重合，不然 A 的两条斜边和 B 差不多"""
    a, b, c = (small(letter + "ooyo") for letter in "ABC")
    assert places.tall(a) == places.tall(b) == places.tall(c) == 10 and np.ptp(np.flatnonzero(b.any(1))) + 1 == 13
    assert places.share([a] * 8 + [b] * 2) == places.share([b] * 8 + [c] * 2) == .8
    dirty = b.copy()
    dirty[20:22, 150:153] = True                                          # 后面的画面有一点亮，字没有变
    assert places.share([b] * 8 + [dirty] * 2) == 1.0


def test_no_name_to_be_read():
    empty, white, yellow, long, bright = (np.full((34, 300, 3), c, np.uint8) for c in (120, 255, (255, 255, 120), 60, 60))
    long[9:29, 60:106] = bright[9:29, 60:109] = 255
    assert all(places.strokes(x) is None for x in (empty, white, yellow, bright)) and places.strokes(long).sum() == 920
    a = places.strokes(shown(fake.sign(1)))
    assert places.share([a] * 5 + [None] * 5) == 1.0 and places.share([a] * 5 + [None] * 6) == 0       # 一大半看不清
    assert places.share([a] * 4) == places.share([]) == 0


@pytest.fixture(scope="module")
def waiting(tmp_path_factory):
    """17 秒，一个打三个：第 2 秒和第 14 秒各一杀，第 10 秒走到了别的地方"""
    d = tmp_path_factory.mktemp("waiting")
    return fake.recording(str(d / "Valorant 2026.01.10 jett 2k.mp4"), 17, [2.0, 14.0], gun="vandal", shots=[1.875, 13.875],
                          alive=[(0, 1, 3), (1.9, 1, 2), (13.9, 1, 1)], signs=[(0, 1), (10, 2)])


def test_how_long_he_stayed_in_one_place(waiting, place):
    r, _ = scan.load(waiting, place.store, place.work)
    first, second = (scan.unpack(k) for k in r["kills"])
    assert first.stayed is None and second.stayed == pytest.approx(8 / 12, abs=.04)


def test_key_frames_that_are_far_apart(waiting):
    """有的录像几秒才有一个关键帧，只看它们看不出来：中间的也读"""
    assert places.stayed(waiting, reader.probe(waiting), [0.0, 4.0, 8.0, 12.0, 16.0], 2.12, 14.12) == pytest.approx(8 / 12, abs=.04)


def test_a_decoder_that_stops_halfway(waiting, monkeypatch):
    """第一种办法只解得出前面几张：后面的换一种读，不能只看前面就说他一直在那里"""
    info, keys, real, calls = reader.probe(waiting), [i / 4 for i in range(68)], reader.decode, []

    def flaky(path, info, sheet, way, a, b, dense, on_frame):
        calls.append(way[0])
        return real(path, info, sheet, reader.CPU, a, b, dense, on_frame if way == ["good"] else lambda t, img: t < 4 and on_frame(t, img))
    monkeypatch.setattr(reader, "decode", flaky)
    monkeypatch.setattr(reader, "ways", lambda info, dense: [["bad"], ["good"]][:2 if good else 1])
    good = True
    assert places.stayed(waiting, info, keys, 2.0, 14.0) == pytest.approx(32 / 49, abs=.03) and calls == ["bad", "bad", "good"]
    good = False
    assert places.stayed(waiting, info, keys, 2.0, 14.0) == 0


def test_only_long_waits_of_the_last_one_alive(monkeypatch):
    """只回去看残局里隔 10 到 60 秒的，别的用不着：还有队友、本来就连着、太久、换了回合、看不清几打几"""
    seen = []
    monkeypatch.setattr(places, "stayed", lambda path, info, keys, a, b: seen.append((a, b)) or .876)
    kills = [Kill(t, before=t, alive=a) for t, a in (
        (10, (2, 4)), (25, (2, 3)), (40, (1, 2)), (50, (1, 2)), (110, (1, 2)), (120.5, (1, 1)), (150, (1, 5)), (170, None), (190, (1, 2)))]
    r = dict(kills=[scan.pack(k) for k in kills], keys=[t / 2 for t in range(400)], info={}, changes=[125.0])
    scan.waits("", r)
    assert [k["stayed"] for k in r["kills"]] == [None, None, .88, None, None, .88, None, None, .88]
    assert seen == [(25, 40), (110, 120.5), (170, 190)]
