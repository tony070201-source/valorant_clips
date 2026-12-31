# -*- coding: utf-8 -*-
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from clipper.ffmpeg import bootstrap  # noqa: E402

bootstrap()
import fake  # noqa: E402

KILLS = [6.0, 7.5, 12.0, 26.0, 28.0]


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
