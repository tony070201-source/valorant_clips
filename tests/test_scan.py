# -*- coding: utf-8 -*-
"""扫描：一个录像只读一遍，认出来的结果存下来以后直接用。"""
import json
import os
import shutil
import subprocess
import sys
import threading
import zipfile

import numpy as np
import pytest

import fake
from clipper import cutter, ffmpeg, files, highlights, reader, scan
from clipper.enemy import Foe
from clipper.killfeed import Kill
from clipper.moves import Move


@pytest.fixture(scope="module")
def tap(tmp_path_factory):
    """16 秒：第 5 秒和第 11 秒各一杀，都是爆头；第一杀只开了一枪，第二杀连开三枪"""
    d = tmp_path_factory.mktemp("tap")
    return fake.recording(str(d / "Valorant 2026.01.04 - 10.00.00.01.mp4"), 16, [5.0, 11.0], gun="vandal",
                          headshot=True, shots=[4.875, 10.625, 10.75, 10.875])


def test_how_each_kill_was_made(tap, place):
    r, did = scan.load(tap, place.store, place.work)
    kills = [scan.unpack(k) for k in r["kills"]]
    assert did == "读了一遍原片" and len(kills) == 2
    assert all(k.gun == "vandal" and k.headshot and not k.wall for k in kills)
    assert [k.move.fired for k in kills] == [1, 3]
    assert np.allclose([k.move.shot for k in kills], [4.875, 10.875], atol=.07)
    assert max(k.move.degrees for k in kills) < 5
    assert all(any(a - .07 < t < b + .07 for a, b in r["fired"]) for t in (4.875, 10.875))              # 打死人的那一枪在里面
    assert all(b - a < 1 and min(abs(a - 4.875), abs(a - 10.7)) < .3 for a, b in r["fired"])            # 别的时候没有
    assert os.listdir(place.work) == []


def test_the_walk_between_two_fights_is_left_out(tmp_path, place):
    """第 5 秒和第 27 秒各一杀，中间只开过一枪没打中人：打完 2 秒就剪，下次开枪前 2 秒接上"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.08 jett 2k.mp4"), 34, [5.0, 27.0], gun="vandal",
                       shots=[4.875, 15.0, 25.0, 26.875])
    r, _ = scan.load(p, place.store, place.work)
    (clip,), _, _, _ = highlights.plan(r, True, place.conf)
    (a, b), (c, d) = clip.segs
    assert a == 0 and 6.8 < b < 7.6 and 22.4 < c < 23.1 and 32.8 < d < 33.1


def test_pictures_read_afterwards_are_put_in_order(tmp_path, place):
    """中间卡过、后来才补读的画面存在最后面：开枪、放技能、下包、换弹的时间不能乱"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.09 jett 2k.mp4"), 20, [5.0, 16.0], gun="vandal",
                       shots=[4.875, 9.0, 15.875], cast=[(2, 11.0)], busy=[(6.0, 8.0)], filled=[13.5])
    r, _ = scan.load(p, place.store, place.work, keep=True)
    assert [round(a) for a, _ in r["fired"]] == [5, 5, 9, 16, 16]
    assert np.allclose(r["cast"], [[5.75, 8.0], [10.25, 12.5]], atol=.3) and np.allclose(r["reloads"], [[11.75, 14.0]], atol=.3)
    folder = str(tmp_path / "small")
    with zipfile.ZipFile(os.path.join(place.store, scan.stem(p) + ".zip")) as z:
        z.extractall(folder)
    with open(os.path.join(folder, "info.json"), encoding="utf-8") as f:
        meta = json.load(f)
    seen = [x.copy() for x in ffmpeg.pictures(os.path.join(folder, "sheet.mp4"), reader.SCAN[:2])]
    order = sorted(range(len(seen)), key=lambda i: 8 < meta["times"][i] < 13)
    with ffmpeg.encoder(reader.SCAN[:2], os.path.join(folder, "sheet.mp4"), 0) as add:
        for i in order:
            add(seen[i])
    scan.write_json(dict(meta, times=[meta["times"][i] for i in order]), os.path.join(folder, "info.json"))
    again = scan.recognise(folder)
    assert order != sorted(order) and all(again[x] == r[x] for x in ("fired", "cast", "reloads"))


def test_how_many_were_alive_before_each_kill(tmp_path, place):
    """一个打三个：第 5 秒倒下一个，第 11 秒又倒下一个。看的是打死他之前，不是之后"""
    p = fake.recording(str(tmp_path / "Valorant 2026.01.05 - 10.00.00.01.mp4"), 16, [5.0, 11.0], gun="vandal",
                       shots=[4.875, 10.875], alive=[(0, 1, 3), (4.9, 1, 2), (10.9, 1, 1)])
    r, _ = scan.load(p, place.store, place.work)
    assert [scan.unpack(k).alive for k in r["kills"]] == [(1, 3), (1, 2)]


def test_saved_results_are_used_again(tap, place, monkeypatch):
    first, _ = scan.load(tap, place.store, place.work, keep=True)
    assert sorted(os.listdir(place.store)) == [scan.stem(tap) + e for e in (".json", ".zip")]
    monkeypatch.setattr(scan, "watch", None)                  # 从这里起再去读原片就会报错
    assert scan.load(tap, place.store, place.work) == (first, "用存好的结果")
    monkeypatch.setattr(scan, "RECOGNISER", scan.RECOGNISER + 1)
    again, did = scan.load(tap, place.store, place.work)      # 识别办法变了：用留着的小图重新认
    assert did == "从扫描的小图里认" and again["kills"] == first["kills"]
    assert scan.load(tap, place.store, place.work)[1] == "用存好的结果"


def test_saved_results_go_with_a_new_name(tap, place, tmp_path, monkeypatch):
    """录像改了名，存着的结果和小图也改成一样的名字，就不用再读原片。里面写着的旧名字不算数"""
    first, _ = scan.load(tap, place.store, place.work, keep=True)
    new = str(shutil.copy(tap, tmp_path / "another name.mp4"))
    for e in (".json", ".zip"):
        os.rename(os.path.join(place.store, scan.stem(tap) + e), os.path.join(place.store, "another name" + e))
    monkeypatch.setattr(scan, "watch", None)                  # 从这里起再去读原片就会报错
    assert scan.load(new, place.store, place.work) == (dict(first, name="another name"), "用存好的结果")
    monkeypatch.setattr(scan, "RECOGNISER", scan.RECOGNISER + 1)
    again, did = scan.load(new, place.store, place.work)
    assert did == "从扫描的小图里认" and again["name"] == "another name"


def test_reads_the_recording_again_when_the_pictures_are_not_enough(tap, place, monkeypatch):
    """当初没认出来的击杀，留着的小图里没有它前后那两秒：回去读原片，小图也换成新的"""
    first, _ = scan.load(tap, place.store, place.work, keep=True)
    packed = os.path.join(place.store, scan.stem(tap) + ".zip")
    folder = os.path.join(place.work, "x")
    with zipfile.ZipFile(packed) as z:
        z.extractall(folder)
    with open(os.path.join(folder, "info.json"), encoding="utf-8") as f:
        meta = json.load(f)
    scan.write_json(dict(meta, clips=meta["clips"][:1]), os.path.join(folder, "info.json"))
    scan.zip_up(folder, packed)
    shutil.rmtree(folder)
    monkeypatch.setattr(scan, "RECOGNISER", scan.RECOGNISER + 1)
    again, did = scan.load(tap, place.store, place.work)
    assert did == "读了一遍原片" and again["kills"] == first["kills"]
    with zipfile.ZipFile(packed) as z:
        assert len(json.loads(z.read("info.json"))["clips"]) == len(meta["clips"]) == 2


def test_says_so_when_the_small_pictures_cannot_be_stored(tap, place, monkeypatch):
    """磁盘满了之类的：说出原因，也不能留下一个"没有击杀"的结果"""
    real = scan.encoder
    monkeypatch.setattr(scan, "encoder", lambda size, dst, crf: real(size, os.path.join(place.work, "没有这个文件夹", "x.mp4"), crf))
    with pytest.raises(RuntimeError, match="(?s)小图没存下来.*No such file"):
        scan.load(tap, place.store, place.work)
    assert os.listdir(place.store) == [] and os.listdir(place.work) == []


@pytest.mark.parametrize("error, folder", [(KeyboardInterrupt, "没有这个文件夹"), (ZeroDivisionError, "没有这个文件夹"), (PermissionError, "")])
def test_what_went_wrong_before_storing_is_not_covered_up(place, error, folder):
    """读原片时出的错、按了 Ctrl+C，要原样传出去，不能说成没存下来，也不能当作没事"""
    with pytest.raises(error):
        with ffmpeg.encoder((64, 36), os.path.join(place.work, folder, "x.mp4"), 23):
            raise error


def test_a_long_log_does_not_block_storing(place, monkeypatch):
    """它一直报错、我们一直给它图：谁也不能等着谁"""
    real, said = subprocess.Popen, []
    chatty = "import sys; sys.stderr.write('x' * 300000 + '满了'); sys.stderr.flush(); sys.stdin.buffer.read(); sys.exit(1)"
    monkeypatch.setattr(ffmpeg.subprocess, "Popen", lambda args, **how: said.append(real([sys.executable, "-X", "utf8", "-c", chatty], **how)) or said[0])

    def store():
        try:
            with ffmpeg.encoder((640, 360), os.path.join(place.work, "x.mp4"), 23) as add:
                for _ in range(20):
                    add(np.zeros((360, 640, 3), np.uint8))
        except RuntimeError as e:
            said.append(str(e))
    t = threading.Thread(target=store, daemon=True)
    t.start()
    t.join(20)
    said[0].kill()
    assert not t.is_alive() and said[1].startswith("小图没存下来") and said[1].endswith("满了")


def test_never_takes_half_of_the_small_pictures_for_all(tap, place, monkeypatch):
    real = scan.pictures
    monkeypatch.setattr(scan, "pictures", lambda path, size: list(real(path, size))[:-1])
    with pytest.raises(RuntimeError, match="不完整"):
        scan.load(tap, place.store, place.work)
    assert os.listdir(place.store) == []


def test_a_recording_without_any_picture_says_that(tap, place, monkeypatch):
    """一张都没解出来的，不能说成没存下来"""
    monkeypatch.setattr(reader, "read", lambda path, info, sheet, sink: reader.Reading())
    with pytest.raises(RuntimeError, match="解码失败"):
        scan.load(tap, place.store, place.work)


def test_another_recording_with_the_same_name_is_read_again(tap, place):
    with open(os.path.join(place.store, scan.stem(tap) + ".json"), "w", encoding="utf-8") as f:
        json.dump(dict(recogniser=scan.RECOGNISER, size=1), f)
    assert scan.load(tap, place.store, place.work)[1] == "读了一遍原片"


def test_whole_matches_are_left_alone(tap, place, monkeypatch):
    monkeypatch.setattr(scan, "MAX_MINUTES", .1)
    with pytest.raises(scan.TooLong):
        scan.load(tap, place.store, place.work)
    assert os.listdir(place.store) == [] and os.listdir(place.work) == []


def test_a_kill_survives_being_saved():
    k = Kill(5.123456, 4.9, 9.8, 3, True, False, "sheriff", True, False, (300.0, 512.5), (1, 3), .85)
    k.move, k.foe = Move(5.0, 5.0, 1, 33.3333, .1, 420.0), Foe(.25, 30.0, 12.3456, 4.0, None)
    back = scan.unpack(json.loads(json.dumps(scan.pack(k))))
    assert back.foe == Foe(.25, 30.0, 12.346, 4.0, None) and back.alive == (1, 3) and back.stayed == .85
    assert (back.t, back.number, back.ult, back.gun, back.headshot) == (5.123, 3, True, "sheriff", True)
    assert tuple(back.place) == k.place and back.move.degrees == 33.333 and back.move.fired == 1
    plain = scan.unpack(scan.pack(Kill(1.0)))
    assert plain.move is None and plain.foe is None and plain.alive is None and plain.stayed is None


def test_only_sniper_kills_are_followed_back(monkeypatch):
    shot, foe = Move(5.0, 4.9, 1, 10.0, .1, 200.0), Foe(.3, 10.0, 5.0, 4.0, None)
    monkeypatch.setattr(scan.moves, "study", lambda *a, **kw: shot)
    monkeypatch.setattr(scan.enemy, "study", lambda *a, **kw: foe)
    for gun, expected in (("operator", foe), ("vandal", None)):
        k = Kill(5.0, gun=gun)
        scan.study(k, [(4 + i / 60, np.zeros((580, 720, 3), np.uint8)) for i in range(80)], dict(w=1920, h=1080))
        assert k.move == shot and k.foe == expected


def test_old_scans_with_a_damaged_start():
    """早先的扫描把坏掉的开头里偶尔解出来的一小截也算进去了，要跳过"""
    keys = [0.0, .5, 1.0] + [9.0 + i / 2 for i in range(40)]
    meta = dict(version=2, keys=keys, start=0.0, info=dict(codec="h264"))
    assert scan.trusted(meta) == 9.0
    assert scan.trusted(dict(meta, version=3)) == 0.0
    assert scan.trusted(dict(meta, keys=[i / 2 for i in range(40)])) == 0.0


def test_only_the_seconds_around_kills_are_kept():
    a, b = [Kill(5.0, 4.75), Kill(6.0, 5.75)], [Kill(20.0, 19.75)]
    assert scan.windows(a + b, 0.0, 20.2) == [[4.75 - scan.BEFORE + .25, 6.5], [19.75 - scan.BEFORE + .25, 20.2]]


def test_the_example_shows_the_defaults():
    with open(os.path.join(files.ROOT, "local_config.example.json"), encoding="utf-8") as f:
        example = json.load(f)
    assert example.pop("timing") == cutter.TIMING
    assert dict(example, captures=None, timing={}) == files.DEFAULTS


def test_settings(tmp_path, monkeypatch):
    p = tmp_path / "local_config.json"
    monkeypatch.setattr(files, "CONFIG", str(p))
    assert files.settings() == files.DEFAULTS
    p.write_text('{"captures": "D:/录像", "flick_degrees": 30}', encoding="utf-8-sig")
    assert files.settings() == dict(files.DEFAULTS, flick_degrees=30, captures="D:/录像")
    p.write_text("{'captures': 1}", encoding="utf-8")
    with pytest.raises(SystemExit, match="写错"):
        files.settings()
