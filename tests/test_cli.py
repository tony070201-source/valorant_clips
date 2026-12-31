# -*- coding: utf-8 -*-
"""整个程序：双击以后从头跑到尾。"""
import csv
import hashlib
import json
import os
import shutil
import sys

import pytest

import fake
from clipper import cli, files, highlights
from clipper.highlights import Look, Result


def md5(folder):
    out = {}
    for n in sorted(os.listdir(folder)):
        with open(os.path.join(folder, n), "rb") as f:
            out[n] = hashlib.md5(f.read()).hexdigest()
    return out


def test_counts_recordings_and_clips(place, monkeypatch):
    """一个录像可以剪出好几个，窗口里录像和成品分开数"""
    looks = {"a": Look("看比分", "3k，snipe", 34.0, 2.0, "", 2), "b": Look("看比分", "4k", 26.0, 1.0, "", 1), "c": Look("", why="没有")}
    done = {n: Result("剪好", 4, x.seconds, x.gb, "", x.files) for n, x in looks.items()}
    monkeypatch.setattr(cli, "together", lambda f, args, stop=None: ((n, done[n]) for n, *_ in args))
    said = []
    end = cli.cut_all([(n + ".mp4", False) for n in looks], place.job, said.append, looks)
    assert "从 2 个录像里剪 3 个，一共 1 分钟，大约 3 GB" in said[0]
    assert any("a  剪好  4 杀 34 秒 2.00 GB，2 个" in s for s in said) and not any("GB，1 个" in s for s in said)
    assert end == "剪好 2 个录像，新成品 3 个，共 3.0 GB"


@pytest.fixture
def home(tmp_path, match, monkeypatch):
    """录像文件夹：改过名的、没改过名的（一个有 3 杀，一个只有一枪爆头，一个什么都没有）、朋友的"""
    val = tmp_path / "captures" / "Valorant"
    os.makedirs(val)
    shutil.copy(match, val)
    shutil.copy(match, val / "VALORANT   2026-01-02 10-00-00.mp4")
    os.utime(val / "VALORANT   2026-01-02 10-00-00.mp4", (1.7e9, 1.7e9))             # 不是和上面那个同时录的
    shutil.copy(match, val / "Valorant 2026.01.02 teammate 4k.mp4")
    how = dict(gun="sheriff", headshot=True)
    fake.recording(str(val / "Valorant 2026.01.03 - 10.00.00.01.mp4"), 14, [7.0], shots=[6.875], **how)
    fake.recording(str(val / "Valorant 2026.01.04 - 10.00.00.01.mp4"), 14, [7.0], shots=[6.75, 6.875], **how)
    (val / "Valorant 2026.01.05 - 10.00.00.01.mp4").write_bytes(b"\0" * 5000)       # 坏掉的文件
    for f in tmp_path.rglob("*.png"):
        f.unlink()
    monkeypatch.setattr(cli, "RESERVE_GB", 0)
    monkeypatch.setattr(files, "CONFIG", str(tmp_path / "local_config.json"))
    (tmp_path / "local_config.json").write_text(json.dumps(dict(store=str(tmp_path / "_scan"))), encoding="utf-8")
    return tmp_path


def start(monkeypatch, home, *flags, answers=(), path="captures"):
    answers = list(answers)
    monkeypatch.setattr("builtins.input", lambda *_: answers.pop(0))
    monkeypatch.setattr(sys, "argv", ["x", str(home / path)] + list(flags))
    cli.main()
    assert answers == []
    out, rows = home / "captures" / "Highlights", {}
    if not out.exists():
        return [], rows
    if os.path.exists(out / "_check" / "report.csv"):
        with open(out / "_check" / "report.csv", encoding="utf-8-sig", newline="") as f:
            rows = {r["片段"]: r for r in csv.DictReader(f)}
    return sorted(n for n in os.listdir(out) if n.endswith(".mp4")), rows


def test_everything(home, monkeypatch, capsys):
    val = str(home / "captures" / "Valorant")
    before = md5(val)
    clips, rows = start(monkeypatch, home, "--all")
    assert clips == ["VALORANT   2026-01-02 10-00-00 - 3k.mp4",
                     "Valorant 2026.01.01 jett 3k - highlight.mp4",
                     "Valorant 2026.01.03 - 10.00.00.01 - 1tap.mp4"]
    assert {n: r["结果"] for n, r in rows.items()} == {
        "VALORANT   2026-01-02 10-00-00": "剪好", "Valorant 2026.01.01 jett 3k": "剪好",
        "Valorant 2026.01.03 - 10.00.00.01": "剪好", "Valorant 2026.01.04 - 10.00.00.01": "没剪",
        "Valorant 2026.01.05 - 10.00.00.01": "出错"}
    assert rows["Valorant 2026.01.03 - 10.00.00.01"]["秒"] == "6"       # 只有一杀的剪得很短
    assert md5(val) == before                                           # 原片都没动
    assert not os.path.exists(home / "_valorant_clips_tmp")
    said = capsys.readouterr().out
    assert "从 3 个录像里剪 3 个" in said and "skip_words 的 1 个没剪" in said
    assert "剪好 3 个录像，新成品 3 个，共 " in (home / "_scan" / "log.txt").read_text(encoding="utf-8")
    # 再双击一次：剪好的不会重剪，清单里还是每个录像一行
    kept = md5(str(home / "captures" / "Highlights" / "_check"))
    again, rows2 = start(monkeypatch, home, "--all")
    assert again == clips and rows2 == rows and "以前剪好的" not in capsys.readouterr().out
    assert kept.keys() == md5(str(home / "captures" / "Highlights" / "_check")).keys()


def test_clips_are_sorted_into_folders(home, monkeypatch, capsys):
    """先剪好一个放在一起，再在设置里写上 folders：剪好的不重剪，和新剪的都分进去"""
    val, out, name = home / "captures" / "Valorant", home / "captures" / "Highlights", "Valorant 2026.01.01 jett 3k"
    (val / "Valorant 2026.01.05 - 10.00.00.01.mp4").unlink()
    new = str(val / "Valorant 2026.01.06 - 10.00.00.01.mp4")
    fake.recording(new, 14, [7.0], shots=[6.875], gun="sheriff", headshot=True, me="mika")
    os.utime(new, (1.6e9, 1.6e9))                                       # 不是和 01.03 那个同时录的
    (clip,), _ = start(monkeypatch, home, "--named")
    before = os.stat(out / clip).st_mtime_ns
    (home / "local_config.json").write_text(json.dumps(dict(
        store=str(home / "_scan"), folders=["account", "kills"], accounts=dict(me=name))), encoding="utf-8")
    old = home / "_scan" / (name + ".json")                             # 而且是用旧办法认的，里面没有名字
    r = json.loads(old.read_text(encoding="utf-8"))
    old.write_text(json.dumps(dict(r, recogniser=1)), encoding="utf-8")
    assert start(monkeypatch, home, "--named", "--dry-run")[0] == [clip]                    # 只算一算的，什么都不动
    capsys.readouterr()
    loose, rows = start(monkeypatch, home, "--all")
    said = capsys.readouterr().out
    clips = {p.relative_to(out).as_posix() for p in out.rglob("*.mp4")}
    assert loose == [] and clips == {
        "me/3杀/" + clip, "帐号 1/1杀/Valorant 2026.01.06 - 10.00.00.01 - 1tap.mp4",
        "没认出帐号/3杀/VALORANT   2026-01-02 10-00-00 - 3k.mp4", "没认出帐号/1杀/Valorant 2026.01.03 - 10.00.00.01 - 1tap.mp4"}
    assert said.count("第 1 步") == 1 and "以前剪好的有 1 个录像要重新认一遍" in said and "以前剪好的 1 个分进了文件夹" in said and "先叫“帐号 1”" in said
    assert os.stat(out / "me" / "3杀" / clip).st_mtime_ns == before and rows[name]["结果"] == "剪好"
    again, rows2 = start(monkeypatch, home, "--all")
    said = capsys.readouterr().out
    assert rows2 == rows and {p.relative_to(out).as_posix() for p in out.rglob("*.mp4")} == clips
    assert "从 0 个录像里剪 0 个" in said and "文件夹" not in said.split("第 2 步")[1].split("第 3 步")[0]
    assert said.count("第 1 步") == 1


def test_the_list_catches_up_after_an_interrupted_run(home, monkeypatch):
    """上次剪到一半就关掉了，或者清单一直被表格软件占着：下次把少的行补上，成品不重剪"""
    with monkeypatch.context() as m:
        m.setattr(cli.Report, "write", lambda *a, **kw: False)
        clips, rows = start(m, home, "--all")
    assert len(clips) == 3 and rows == {}
    out = home / "captures" / "Highlights"
    before = {n: os.stat(out / n).st_mtime_ns for n in clips}
    again, rows = start(monkeypatch, home, "--all")
    assert again == clips and {n: os.stat(out / n).st_mtime_ns for n in clips} == before
    assert sorted(r["结果"] for r in rows.values()) == ["出错", "剪好", "剪好", "剪好", "没剪"]
    r = rows["VALORANT   2026-01-02 10-00-00"]
    assert r["击杀"] == "3" and "3k 1 处" in r["说明"] and "原片 " in r["说明"] and float(r["GB"]) > 0


def test_a_clip_from_older_settings_is_listed_as_it_is(home, monkeypatch):
    clips, rows = start(monkeypatch, home, "--named")
    os.remove(home / "captures" / "Highlights" / "_check" / "report.csv")
    (home / "local_config.json").write_text(json.dumps(dict(store=str(home / "_scan"), timing=dict(before=1))), encoding="utf-8")
    again, rows2 = start(monkeypatch, home, "--named")
    (old,), (new,) = rows.values(), rows2.values()
    assert again == clips and "以前的设置" in new["说明"] and abs(float(new["秒"]) - float(old["秒"])) <= 1


def test_the_list_is_written_after_every_clip(home, monkeypatch):
    lengths = []
    write = cli.Report.write

    def count(self, *a, **kw):
        lengths.append(sum(r[1] == "剪好" for r in self.rows.values()))
        return write(self, *a, **kw)
    monkeypatch.setattr(cli.Report, "write", count)
    start(monkeypatch, home, "--all")
    assert {0, 1, 2, 3} <= set(lengths)


def test_asks_what_to_cut(home, monkeypatch):
    clips, _ = start(monkeypatch, home, answers=["1"])
    assert clips == ["Valorant 2026.01.01 jett 3k - highlight.mp4"]
    clips, _ = start(monkeypatch, home, answers=[""])                   # 直接回车就是全部
    assert len(clips) == 3


def test_one_recording_dropped_on_the_program(home, monkeypatch):
    clips, _ = start(monkeypatch, home, path="captures/Valorant/Valorant 2026.01.03 - 10.00.00.01.mp4")
    assert clips == ["Valorant 2026.01.03 - 10.00.00.01 - 1tap.mp4"]     # 和别的成品放在一起，不用再问


def test_only_listing_what_would_be_cut(home, monkeypatch, capsys):
    clips, _ = start(monkeypatch, home, "--all", "--dry-run")
    assert clips == [] and os.listdir(home / "captures") == ["Valorant"]
    assert "没有剪" in capsys.readouterr().out
    with open(home / "_scan" / "plan.csv", encoding="utf-8-sig", newline="") as f:
        plan = {r["录像"]: r for r in csv.DictReader(f)}
    assert plan["VALORANT   2026-01-02 10-00-00"]["高光"] == "3k"
    assert plan["Valorant 2026.01.03 - 10.00.00.01"]["高光"] == "1tap"
    assert "没有算得上高光的" in plan["Valorant 2026.01.04 - 10.00.00.01"]["不剪的原因"]
    assert "出错" in plan["Valorant 2026.01.05 - 10.00.00.01"]["不剪的原因"]


def test_a_second_window_waits_for_the_first(home, monkeypatch, capsys):
    os.makedirs(home / "_scan")
    first = files.only_one(str(home / "_scan" / "running.lock"))
    clips, _ = start(monkeypatch, home, "--named")
    assert clips == [] and "已经有一个窗口在跑" in capsys.readouterr().out
    first.close()
    clips, _ = start(monkeypatch, home, "--named")
    assert len(clips) == 1


def recordings(folder, *names):
    os.makedirs(folder / "Valorant")
    for n in names:
        (folder / n).write_bytes(b"x")
    return str(folder)


def names(paths):
    return [os.path.basename(p) for p in paths]


def test_the_same_moment_saved_twice_is_cut_once(home, monkeypatch):
    old = home / "captures" / "Valorant" / "VALORANT   2026-01-02 10-00-00.mp4"
    new = old.with_name("VALORANT   2026-01-02 10-00-03.mp4")
    shutil.copy2(old, new)
    os.utime(new, (old.stat().st_mtime + 3,) * 2)
    start(monkeypatch, home, "--all", "--dry-run")
    with open(home / "_scan" / "plan.csv", encoding="utf-8-sig", newline="") as f:
        rows = {r["录像"]: r for r in csv.DictReader(f)}
    assert rows[old.stem]["高光"] == "" and "和 %s 是同一段" % new.stem in rows[old.stem]["不剪的原因"]
    assert rows[new.stem]["高光"] == "3k" and rows[new.stem]["不剪的原因"] == ""
    (home / "captures" / "Highlights").mkdir()                 # 以前剪过旧的那一个：新的就不用剪了
    (home / "captures" / "Highlights" / (old.stem + " - 3k.mp4")).write_bytes(b"")
    start(monkeypatch, home, "--all", "--dry-run")
    with open(home / "_scan" / "plan.csv", encoding="utf-8-sig", newline="") as f:
        rows = {r["录像"]: r for r in csv.DictReader(f)}
    assert old.stem not in rows and "和 %s 是同一段" % old.stem in rows[new.stem]["不剪的原因"]
    saved = home / "_scan" / (old.stem + ".json")              # 旧的那一个是用旧办法认的，也还能拿来比
    r = json.loads(saved.read_text(encoding="utf-8"))
    del r["deaths"], r["held"], r["won"]
    saved.write_text(json.dumps(dict(r, recogniser=1)), encoding="utf-8")
    recordings = [(str(old), False, True), (str(new), False, False)]
    assert highlights.repeated(recordings, str(home / "_scan"), files.DEFAULTS) == {new.stem: old.stem}
    assert highlights.repeated([x[:2] + (False,) for x in recordings], str(home / "_scan"), files.DEFAULTS) == {}


def test_the_other_copy_is_cut_when_one_fails(home, monkeypatch):
    """同一段存了两遍，新的那个剪不成：下次双击改剪旧的"""
    old = home / "captures" / "Valorant" / "VALORANT   2026-01-02 10-00-00.mp4"
    new = old.with_name("VALORANT   2026-01-02 10-00-03.mp4")
    shutil.copy2(old, new)
    os.utime(new, (old.stat().st_mtime + 3,) * 2)
    for f in (home / "captures" / "Valorant").iterdir():
        if f not in (old, new):
            f.unlink()
    real = highlights.check

    def check(clip, path, info, segs):
        assert path != str(new), "成品检查没通过"
        return real(clip, path, info, segs)
    monkeypatch.setattr(highlights, "check", check)
    monkeypatch.setattr(cli, "together", lambda call, jobs, stop=lambda: False: (
        (name, cli.attempt(call, *args)) for name, *args in jobs))                       # 不开别的进程，上面那一改才管用
    clips, rows = start(monkeypatch, home, "--all")
    assert clips == [] and rows[new.stem]["结果"] == "出错" and "是同一段" in rows[old.stem]["说明"]
    clips, rows = start(monkeypatch, home, "--all")
    assert clips == [old.stem + " - 3k.mp4"] and "是同一段" in rows[new.stem]["说明"]


def test_a_copy_without_every_kill_is_not_enough(home, monkeypatch):
    """新的那个画面坏了一段，有一杀剪不进去：旧的完整，也要剪"""
    old = home / "captures" / "Valorant" / "VALORANT   2026-01-02 10-00-00.mp4"
    new = old.with_name("VALORANT   2026-01-02 10-00-03.mp4")
    shutil.copy2(old, new)
    os.utime(new, (old.stat().st_mtime + 3,) * 2)
    start(monkeypatch, home, "--all", "--dry-run")
    recordings, store = [(str(old), False, False), (str(new), False, False)], str(home / "_scan")
    assert highlights.repeated(recordings, store, files.DEFAULTS) == {old.stem: new.stem}
    saved = home / "_scan" / (new.stem + ".json")
    r = json.loads(saved.read_text(encoding="utf-8"))
    keys = [k for k in r["keys"] if not 5 < k < 7]
    saved.write_text(json.dumps(dict(r, damaged=[[5.0, 7.0]], keys=keys, dts=keys)), encoding="utf-8")
    assert highlights.repeated(recordings, store, files.DEFAULTS) == {}


def test_recordings_in_several_folders(tmp_path, capsys):
    raw, other = "Valorant/Valorant 2026.01.02 - 10.00.00.01.mp4", "Valorant/Valorant 2025.09.13 - 10.00.00.02.mp4"
    a = recordings(tmp_path / "a", raw, "Valorant/2026.01.01 jett 3k.mp4", "Valorant/notes.txt", "2026.01.01 trip.mp4",
                   "Desktop 2026.01.02 - 10.00.00.01.mp4", "Valorant 2026.01.03 - 10.00.00.01.mp4")
    b = recordings(tmp_path / "b", raw, other)
    conf = dict(files.DEFAULTS, captures=a, more_captures=[b, str(tmp_path / "gone")])
    base, named, unnamed, skipped = cli.find(a, conf)
    assert base == a and names(named) == ["2026.01.01 jett 3k.mp4"] and skipped == []
    assert names(unnamed) == ["Valorant 2026.01.03 - 10.00.00.01.mp4"] + names([raw, other])     # 两边都有的只算一个
    assert os.path.dirname(unnamed[1]) == os.path.join(a, "Valorant")
    assert "找不到 %s" % (tmp_path / "gone") in capsys.readouterr().out
    # 单独剪别的文件夹里的一个，成品也和别的放在一起；没写进设置的文件夹还是放在它自己那里
    assert cli.find(os.path.join(b, other), conf)[0] == a
    assert cli.find(os.path.join(b, other), files.DEFAULTS)[0] == b


def test_a_name_from_a_script_is_not_ones_own(tmp_path):
    """names.csv 里写着的是脚本起的名字：当没改过名的，不管在哪个文件夹里、大小写一不一样。自己又改过一次的不在里面，就是改过名的"""
    a = recordings(tmp_path / "a", "Valorant 2026.01.01 jett 3k.mp4", "Valorant/Valorant 2026.01.02 jett 4k.mp4",
                   "Valorant/Valorant 2026.01.02 jett lucky 4k.mp4")
    assert files.given(str(tmp_path)) == set()                                                    # 还没有这个文件
    (tmp_path / "names.csv").write_text("原来的名字,Valorant 2026.01.02 jett lucky 4k\n\n只有一格\n"        # 第一行是标题，不算
                                        "VALORANT   2026-01-01 10-00-00,valorant 2026.01.01 JETT 3k\n"
                                        "VALORANT   2026-01-02 10-00-00,Valorant 2026.01.02 jett 4k \n", encoding="utf-8-sig")
    scripted = files.given(str(tmp_path))
    _, named, unnamed, _ = cli.find(a, files.DEFAULTS, scripted)
    assert names(named) == ["Valorant 2026.01.02 jett lucky 4k.mp4"]
    assert names(unnamed) == ["Valorant 2026.01.02 jett 4k.mp4", "Valorant 2026.01.01 jett 3k.mp4"]
    assert files.automatic("Valorant 2026.01.02 jett 4k", scripted)                               # 不带 .mp4 的，日期里的点不是扩展名
    for path, own in ((named[0], True), (unnamed[1], False)):                                     # 单独剪一个也一样
        assert cli.find(path, files.DEFAULTS, scripted)[1:3] == ([path] * own, [path] * (not own))


def test_highlights_in_recordings_named_by_a_script(home, monkeypatch):
    val, rows = home / "captures" / "Valorant", ["原来的名字,现在的名字"]
    for old, new in (("VALORANT   2026-01-02 10-00-00", "Valorant 2026.01.02 jett 5k"),           # 写着 5 杀，其实是 3 杀
                     ("Valorant 2026.01.03 - 10.00.00.01", "Valorant 2026.01.03 jett 1tap"),
                     ("Valorant 2026.01.04 - 10.00.00.01", "Valorant 2026.01.04 jett")):
        os.rename(val / (old + ".mp4"), val / (new + ".mp4"))
        rows.append("%s,%s" % (old, new))
    os.makedirs(home / "_scan")
    (home / "_scan" / "names.csv").write_text("\n".join(rows), encoding="utf-8")
    clips, _ = start(monkeypatch, home, "--named")
    assert clips == ["Valorant 2026.01.01 jett 3k - highlight.mp4"]                               # 只有这一个是自己起的
    clips, rows = start(monkeypatch, home, "--all")
    assert clips[1:] == ["Valorant 2026.01.02 jett 5k - highlight.mp4", "Valorant 2026.01.03 jett 1tap - highlight.mp4"]
    assert "名字写" not in rows["Valorant 2026.01.02 jett 5k"]["说明"]
    assert rows["Valorant 2026.01.04 jett"]["结果"] == "没剪"                                       # 自己起的名字就会剪


def test_leaves_out_what_the_settings_say(tmp_path):
    a = recordings(tmp_path / "a", "Valorant/Valorant 2026.01.02 - 10.00.00.01.mp4", "Valorant/2026.01.01 jett 3k.mp4",
                   "Valorant/Valorant 2026.01.03 - 10.00.00.01.mp4", "Valorant/2026.01.01 Teammate 4k.mp4")
    _, named, unnamed, skipped = cli.find(a, dict(files.DEFAULTS, skip_words=["teammate", "2026.01.03 - 10.00.00"]))
    assert names(named) == ["2026.01.01 jett 3k.mp4"] and names(unnamed) == ["Valorant 2026.01.02 - 10.00.00.01.mp4"]
    assert names(skipped) == ["2026.01.01 Teammate 4k.mp4", "Valorant 2026.01.03 - 10.00.00.01.mp4"]


def test_a_folder_on_the_command_line_is_the_only_one(home, monkeypatch):
    other = recordings(home / "other", "Valorant/Valorant 2026.02.01 - 10.00.00.01.mp4")
    (home / "local_config.json").write_text(json.dumps(dict(
        captures=str(home / "captures"), more_captures=other, store=str(home / "_scan"))), encoding="utf-8")
    seen = []
    monkeypatch.setattr(cli, "everything", lambda path, conf, *a: seen.append((path, conf["more_captures"])))
    for args in ([], [str(home / "captures")]):
        monkeypatch.setattr(sys, "argv", ["x"] + args)
        cli.main()
    assert seen == [(str(home / "captures"), [other]), (str(home / "captures"), [])]


def test_scan_only(home, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["x", str(home / "captures"), "--scan"])
    cli.main()
    assert len([n for n in os.listdir(home / "_scan") if n.endswith(".zip")]) == 4
    assert os.listdir(home / "captures") == ["Valorant"]


def test_stops_when_the_disk_is_almost_full(home, monkeypatch, capsys):
    monkeypatch.setattr(cli, "RESERVE_GB", 10 ** 6)
    clips, rows = start(monkeypatch, home, "--named")
    said = capsys.readouterr().out
    assert clips == [] and rows == {} and "放不下全部" in said and "还有 1 个录像没剪" in said


def test_an_error_does_not_stop_the_others():
    got = dict(cli.together(int, [("a", "1"), ("b", "x"), ("c", "3")], workers=2))
    assert got["a"] == 1 and got["c"] == 3 and isinstance(got["b"], cli.Failed) and "x" in got["b"]


def test_goes_on_after_a_process_dies():
    slow = "__import__('time').sleep(.2) or %d"              # 它崩的时候，别的正做到一半
    jobs = [("a", "1"), ("b", "__import__('os')._exit(1)")] + [("c%d" % i, slow % i) for i in range(9)]
    got = list(cli.together(eval, jobs, workers=2))
    assert len(got) == len(jobs)
    got = dict(got)
    assert isinstance(got.pop("b"), cli.Failed)
    assert got == dict({"c%d" % i: i for i in range(9)}, a=1)               # 别的都没被连累


def test_starts_nothing_new_once_told_to_stop():
    done = []
    for name, _ in cli.together(int, [(str(i), str(i)) for i in range(20)], lambda: len(done) >= 3, workers=2):
        done.append(name)
    assert 3 <= len(done) <= 6


def test_the_list_is_updated_not_repeated(tmp_path):
    p = str(tmp_path / "report.csv")
    r = cli.Report(p)
    r.put("a", Result("出错", note="坏了"))
    r.put("b", Result("剪好", 3, 20.0, 1.234, "好"))
    assert r.write()
    r = cli.Report(p)
    r.put("a", Result("剪好", 4))
    r.put("b", Result("已有"))
    assert r.write()
    with open(p, encoding="utf-8-sig", newline="") as f:
        assert list(csv.reader(f))[1:] == [["a", "剪好", "4", "0", "0.00", ""], ["b", "剪好", "3", "20", "1.23", "好"]]


def test_a_list_opened_in_excel_can_wait(tmp_path, monkeypatch):
    r = cli.Report(str(tmp_path / "report.csv"))
    r.put("a", Result("剪好", 3))

    def busy(*args, **kw):
        raise PermissionError(13, "被别的软件占着")
    with monkeypatch.context() as m:
        m.setattr(files, "patiently", busy)
        assert not r.write()
    assert r.write() and os.path.exists(r.path)
