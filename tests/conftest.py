# -*- coding: utf-8 -*-
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from clipper.ffmpeg import bootstrap  # noqa: E402

bootstrap()
import fake  # noqa: E402

from clipper import cutter, files, highlights, scan  # noqa: E402

KILLS = [6.0, 7.5, 12.0, 26.0, 28.0]
TWO = "Valorant 2026.01.07 - 10.00.00.01"
NAMES = [TWO + " (1 of 2) - 3k.mp4", TWO + " (2 of 2) - 1tap.mp4"]


@pytest.fixture(scope="session")
def match(tmp_path_factory):
    """36 秒：第一回合 3 杀（6、7.5、12 秒），15 秒时比分变，第二回合 2 杀（26、28 秒）"""
    d = tmp_path_factory.mktemp("rec")
    return fake.recording(str(d / "Valorant 2026.01.01 jett 3k.mp4"), 36, KILLS, others=[9.0, 27.0],
                          scores=[(0, 3), (15, 4)])


@pytest.fixture(scope="session")
def damaged(tmp_path_factory, match):
    """同一个录像，前 4 秒是坏的"""
    d = tmp_path_factory.mktemp("bad")
    p = str(d / "Valorant 2026.01.02 jett 3k.mp4")
    with open(match, "rb") as f, open(p, "wb") as g:
        g.write(f.read())
    return fake.damage(p, 4.0)


@pytest.fixture(scope="session")
def two_rounds(tmp_path_factory):
    """没改过名的：第一回合 3 杀，15 秒时比分变，第二回合是一枪爆头"""
    p = str(tmp_path_factory.mktemp("two") / (TWO + ".mp4"))
    return fake.recording(p, 32, [6.0, 7.5, 9.0, 26.0], scores=[(0, 3), (15, 4)], shots=[25.875], gun="sheriff", headshot=True)


class Place(object):
    """一套文件夹：录像、成品、识别结果"""

    def __init__(self, root, **conf):
        self.base = str(root / "captures")
        self.out = os.path.join(self.base, "Highlights")
        self.check, self.store = os.path.join(self.out, "_check"), str(root / "_scan")
        for d in (self.check, self.store):
            os.makedirs(d)
        self.work = files.workdir(self.base, self.out)
        self.conf = dict(files.DEFAULTS, **conf)
        self.job = highlights.Job(self.out, self.check, self.store, self.work, self.conf)

    def examine(self, path):
        """认出来的结果，以及自己的击杀时间"""
        r, _ = scan.load(path, self.store, self.work)
        return r, [k.time for k in map(scan.unpack, r["kills"]) if not k.early]

    def segments(self, r, times, **more):
        return cutter.segments([(times, False)], r["keys"], r["info"]["end"], **more)


@pytest.fixture
def place(tmp_path):
    return Place(tmp_path)
