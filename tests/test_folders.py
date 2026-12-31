# -*- coding: utf-8 -*-
"""成品分文件夹：是哪个帐号打的、有几杀；在哪个文件夹里都算剪好了；以前剪好的也分进去。"""
import os

import numpy as np
import pytest

import fake
from clipper import cli, files, folders, highlights, killfeed, scan, shapes
from clipper.killfeed import Kill
from clipper.pick import Scene
from conftest import NAMES, TWO, Place


def seen(name, seeds=range(5), gun="vandal"):
    """打死几个人，提示里自己的名字是 name。返回识别结果里存的样子"""
    rows = [killfeed.find_rows(fake.feed([(0, fake.feed_row(s, gun=gun, me=name)), (1, fake.feed_row(s, mine=False))], s))
            for s in seeds]
    kills = [Kill(float(t), place=(r[0].left, r[0].border)) for t, r in enumerate(rows)]
    return shapes.draw(killfeed.own_name(np.arange(len(rows)), rows, kills))


def crop(name):
    return name, folders.picture(dict(me=seen(name)))


def stored(place, name, **r):
    """一个已经认好的录像，返回它的路径"""
    path = os.path.join(place.base, name + ".mp4")
    with open(path, "wb") as f:
        f.write(b"x")
    scan.write_json(dict(recogniser=scan.RECOGNISER, size=1, name=name, **r), os.path.join(place.store, name + ".json"))
    return path


# ---------------------------------------------------------------- 是哪个帐号
def test_a_picture_survives_being_written_down(tmp_path):
    a = np.linspace(0, 1, 60).reshape(3, 20) * [[1], [0], [1]]                 # 中间一行全是暗的
    assert np.abs(shapes.parse(shapes.draw(a)) - a).max() < .06 and shapes.draw(np.zeros((0, 0))) == []
    p = tmp_path / "a.txt"
    p.write_text("说明\n...\n\n[one]\n%s\n \n...\n[two]  \n@\n[none]\n\n【 three 】\n说明\n\n@@\n又是说明\n#\n\n说明\n" % "\n".join(shapes.draw(a)),
                 encoding="utf-8")
    assert [(n, b.shape) for n, b in shapes.read(str(p))] == [("one", (3, 20)), ("two", (1, 1)), ("three", (2, 2))]


def test_tells_the_accounts_apart():
    book = [crop(n) for n in ("mika", "mikax", "mi", "Silver Fox", "bolt")]
    for name, _ in book:                                                       # 打死的是别人，用的是别的枪，后面的画面也不一样
        assert folders.whose(dict(name="a", me=seen(name, [9], "sheriff")), book, {}) == name
    assert folders.whose(dict(name="a", me=seen("wasd")), book, {}) is None    # 一样长，没见过
    assert folders.whose(dict(name="a", me=seen("mikax")), book[:1], {}) is None                                # 开头一样，长一点
    assert folders.whose(dict(name="a", me=seen("mika")), book[1:], {}) is None
    assert folders.whose(dict(name="a", me=seen("")), book, {}) == ""          # 看不清名字
    assert folders.whose(dict(name="a", me=[]), [], {}) == "" and folders.whose(dict(name="a", me=seen("mi")), [], {}) is None
    a, end = book[0][1].copy(), folders.ends(book[0][1])
    a[11:13, end + 1] = .5                                                     # 边上模糊一点，结尾就会差一两列
    a[12, end + 7] = a[:3] = a[23] = .9                                        # 右边亮了一个点，上下各有一条亮边
    assert folders.ends(a) == end + 2 and folders.alike(folders.picture(dict(me=seen("mika"))), a) > .9
    a, b = book[2][1], book[2][1].copy()
    b[:, folders.ends(a):folders.ends(a) + 4] = 1                              # 多出来一块的：短的盖到长的上面看不见，反过来才看得见
    assert folders.alike(a, b) == folders.alike(b, a) < .8 < folders.on(b, a)
    long = folders.picture(dict(me=seen("abcdefghijklmnopqrstuvwx", gun="")))                                   # 长得放不下的也不能出错
    assert folders.ends(long) > 165 and folders.alike(long, long) > .9


def test_a_name_is_known_again_when_it_looks_a_bit_different():
    """真录像里位置会差一两格，也没有这么干净：同一个名字常常只有六七成像"""
    book, noise = [crop(n) for n in ("mika", "bolt")], np.random.default_rng(3).normal(0, .5, (24, 172))
    for name, a in book:
        for down, right in ((-1, -2), (1, 2)):
            b = np.clip(np.roll(a, (down, right), (0, 1)) + noise * (np.arange(172) < folders.ends(a) + 2), 0, 1)
            assert .53 < folders.alike(b, a) < .75 and folders.whose(dict(name="a", me=shapes.draw(b)), book, {}) == name


def test_only_the_own_name_is_looked_at():
    """队友的那几行、已经消失了的，都不能混进来；一杀都没有就没有名字"""
    mine, other = fake.feed_row(1, me="mika"), [fake.feed_row(s, gun="sheriff", me="wasd") for s in (2, 3)]
    now, later = (killfeed.find_rows(fake.feed(list(enumerate(x)), 1)) for x in ([mine] + other, other))
    kill = Kill(0.0, last=1.0, place=(now[0].left, now[0].border))
    own = lambda times, rows, kills: killfeed.own_name(times, rows, kills)
    a = folders.picture(dict(me=shapes.draw(own([0.0, 1.0, 2.0, 3.0], [now, now, later, later], [kill]))))
    assert folders.alike(a, crop("mika")[1]) > .9
    assert own([5.0], [now], [kill]).size == 0 and own([0.0], [now], []).size == 0
    late = killfeed.find_rows(fake.feed([(0, fake.feed_row(4, me="wasd"))], 4))                                 # 位置一样，可是那一杀早就过去了
    a = folders.picture(dict(me=shapes.draw(own([0.0, 5.0, 6.0], [now, late, late], [kill]))))
    assert folders.alike(a, crop("mika")[1]) > .9
    clean, rng = own([0.0], [now], [kill]), np.random.default_rng(5)
    white = [now[0]._replace(me=rng.integers(0, 2, now[0].me.shape) * 255.0) for _ in range(2)]                 # 有两条后面正好在闪
    assert np.abs(own([0.0, .2, .4, .6, .8], [now, now, now, white[:1], white[1:]], [kill]) - clean).max() < .1
    beside = [white[0]._replace(border=now[0].border + 30)] * 3                                                 # 左边对得上，右边对不上
    off = [white[0]._replace(left=now[0].left + 3)] * 3                        # 差了 3 格，叠起来会糊：没有更准的才用
    assert np.array_equal(own([0.0, .2, .4], [now, beside, off], [kill]), clean) and own([.2], [off], [kill]).any()


def test_a_name_not_seen_before_gets_a_number(place):
    paths = [stored(place, "r%d" % i, me=seen(n, [i])) for i, n in enumerate(["wasd", "bolt", "wasd", ""])]
    where = lambda **accounts: [folders.whose(scan.stored(p, place.store), folders.known(place.store), accounts) for p in paths]
    assert folders.known(place.store) == [] and where() == [None, None, None, ""]
    assert folders.meet(paths, place.store, {}) == ["帐号 1", "帐号 2"] and folders.meet(paths, place.store, {}) == []
    assert where() == ["帐号 1", "帐号 2", "帐号 1", ""] == where(another=["r9"])
    assert where(hidden=["r0", "r3"]) == ["hidden", "帐号 2", "帐号 1", "hidden"]                       # 自己写明的说了算
    book = os.path.join(place.store, "accounts.txt")
    with open(book, encoding="utf-8") as f:
        text = f.read()
    assert text.startswith(folders.ABOUT)
    with open(book, "w", encoding="utf-8-sig", newline="\r\n") as f:          # 用记事本改了名字，把说明删了
        f.write(text[len(folders.ABOUT):].replace("帐号 1", "mika").strip())
    assert where() == ["mika", "帐号 2", "mika", ""]
    with open(book, "a", encoding="utf-8") as f:                              # 图案只剩一行了：不要，也不能出警告
        f.write("\n\n[坏了]\n@\n")
    assert [n for n, _ in folders.known(place.store)] == ["mika", "帐号 2"]
    one, two = text[len(folders.ABOUT):].strip().split("\n\n")
    with open(book, "w", encoding="utf-8") as f:                              # 改得乱一点：写了说明、空行里有空格、多了少了几行
        f.write("%s\n大号\n.\n \n%s\n小号" % (one.replace("[帐号 1]", "[mika] \n这个是"), "\n".join(two.split("\n")[:-1])))
    assert where() == ["mika", "帐号 2", "mika", ""]
    paths += [stored(place, "r4", me=seen("Silver Fox")), stored(place, "r5", me=seen("mi"))]
    assert folders.meet(paths, place.store, dict(hidden=["r5"])) == ["帐号 3"]                          # 接着数，不和还在用的重了
    assert folders.meet([stored(place, "r6", me=seen("quokkas"))], place.store, {}, ["5杀", "帐号 7"]) == ["帐号 8"]
    with open(book, encoding="utf-8") as f:                                   # 说明只在新建的时候写
        assert folders.ABOUT[:20] not in f.read()
    assert where(hidden=["r5"]) == ["mika", "帐号 2", "mika", "", "帐号 3", "hidden"]
    with open(book, "w", encoding="utf-8") as f:
        f.write(text.replace("帐号 1", "mika").replace("帐号 2", "mika"))     # 两个名字放一起
    assert where()[:3] == ["mika"] * 3


# ---------------------------------------------------------------- 放哪个文件夹
@pytest.mark.parametrize("name, kills, named, only, want", [
    ("jett 3k", [3], True, True, 3), ("jett 4k", [5], True, True, 5),          # 名字里写少了的，听片子的
    ("jett 4k", [3], True, True, 4), ("neon ace", [4], True, True, 5),         # 写多了的，那一杀可能算成了助攻
    ("jett 1v5", [3], True, True, 3), ("jett 4k+2k", [2], True, False, 2), ("op flick", [1], True, True, 1),
    ("almost ace 4k", [4], True, True, 4), ("jett 4k+2k", [2], True, True, 2), ("jett 4k+2k", [3], True, True, 4),
    ("jett 4k+2k", [3], True, False, 3),                                       # 剪成了两个的，这一个本来就够数了
    ("Valorant 2026.01.01 - 10.00.00.01 9k", [2, 1], False, True, 3)])
def test_the_folder_says_how_many_kills(name, kills, named, only, want):
    found = [Scene("x", [Kill(10.0 * i + j) for j in range(n)], False) for i, n in enumerate(kills)]
    assert folders.place(dict(name=name), named, found, only, [], dict(folders=["kills"])) == "%d杀" % want


def test_folders_inside_each_other():
    one, r = [Scene("1k", [Kill(1.0, ult=True)], True)], dict(name="a", me=[])
    where = lambda *folders_, **accounts: folders.place(r, False, one, True, [], dict(folders=folders_, accounts=accounts))
    assert where() == "" and where("kills") == "1杀" and where("account") == "没认出帐号"
    assert where("account", "kills", mika=["a"]) == os.path.join("mika", "1杀")
    assert where("kills", "account", mika=["a"]) == os.path.join("1杀", "mika")
    assert where("account", **{'<a>:b/c\\d"e|f?*. ': ["a"]}) == "_a__b_c_d_e_f__"         # Windows 不让用的字
    assert where("account", **{" . ": ["a"]}) == "_" and where("account", **{"a\tb": ["a"]}) == "a_b"
    assert [where("account", **{n: ["a"]}) for n in ("nul", "Com1.x", "console")] == ["nul_", "Com1_.x", "console"]


def test_a_clip_is_found_in_whatever_folder_it_lies(match, tmp_path, monkeypatch):
    name = scan.stem(match)
    place = Place(tmp_path, folders=["account", "kills"], accounts={"$mika": [name]})
    clip, file = os.path.join("$mika", "3杀", name + " - highlight.mp4"), name + " - highlight.mp4"
    at = lambda *p: os.path.join(place.out, *p)
    assert highlights.do_one(match, True, place.job).state == "剪好" and highlights.finished(name, place.out) == [clip]
    assert highlights.do_one(match, True, place.job).state == "已有" and highlights.recall(match, True, place.job).files == 1
    assert os.listdir(place.check) == [name + ".jpg"] and os.listdir(place.work) == []
    os.makedirs(at("喜欢的"))                                                  # 自己换了个地方：不重剪，也不搬回去
    os.replace(at(clip), at("喜欢的", file))
    assert highlights.do_one(match, True, place.job).state == "已有" and highlights.tidy(match, True, place.job) == [0, 0, 0]
    assert highlights.finished(name, place.out) == [os.path.join("喜欢的", file)]
    os.replace(at("喜欢的", file), at(file))                                    # 以前剪好的，直接放在外面
    with monkeypatch.context() as m:
        m.setattr(files, "patiently", lambda *a, **kw: (_ for _ in ()).throw(PermissionError()))              # 正开着看
        assert highlights.tidy(match, True, place.job) == [0, 1, 0]
    os.makedirs(at("$RECYCLE.BIN"))                                            # 回收站里的不算
    with open(at("$RECYCLE.BIN", file), "wb"), open(at(clip), "wb"):           # 那里已经有一个同名的：不盖掉它
        assert highlights.finished(name, place.out) == [file] and highlights.tidy(match, True, place.job) == [0, 0, 1]
    os.remove(at(clip))
    assert highlights.tidy(match, True, place.job) == [1, 0, 0] and highlights.finished(name, place.out) == [clip]
    os.replace(at(clip), at(file))
    with open(at(name + " (1 of 2) - 3k.mp4"), "wb"), open(at(name + " (2 of 2) - 2k.mp4"), "wb"):             # 按以前的设置剪的
        os.remove(at(file))
        assert highlights.tidy(match, True, place.job) == [0, 0, 2]
    for f in (" (1 of 2) - 3k.mp4", " (2 of 2) - 2k.mp4"):
        os.remove(at(name + f))
    with open(at(name + " - 1tap.mp4"), "wb"):                                 # 个数一样，可是剪的不是同一处
        assert highlights.tidy(match, True, place.job) == [0, 0, 1]


def test_an_account_of_old_clips_gets_a_name_too(match, tmp_path):
    """以前剪好的，帐号还没见过：也要先起个名字再分，不和已经有的文件夹重了"""
    place, name, said = Place(tmp_path, folders=["account"]), scan.stem(match), []
    assert highlights.do_one(match, True, place.job._replace(conf=dict(place.conf, folders=[]))).state == "剪好"
    r = scan.stored(match, place.store)
    scan.write_json(dict(r, me=seen("mika")), os.path.join(place.store, name + ".json"))
    os.makedirs(os.path.join(place.out, "帐号 1"))
    with open(os.path.join(place.out, "帐号 1", "another - highlight.mp4"), "wb"):
        cli.sort_out([], [(match, True)], place.job, said.append)
    assert highlights.finished(name, place.out) == [os.path.join("帐号 2", name + " - highlight.mp4")]
    assert len(said) == 2 and "“帐号 2”" in said[0] and said[1] == "以前剪好的 1 个分进了文件夹"


def test_a_clip_left_outside_joins_the_others_next_time(two_rounds, place):
    """上次剪完第一个就关掉了，那时还没分文件夹：它先留在原地，只剪缺的那个，下次再分进去"""
    assert highlights.do_one(two_rounds, False, place.job).files == 2
    os.remove(os.path.join(place.out, NAMES[1]))
    first, job = os.path.join(place.out, NAMES[0]), place.job._replace(conf=dict(place.conf, folders=["kills"]))
    before = os.stat(first).st_mtime_ns
    r = highlights.do_one(two_rounds, False, job)
    assert (r.state, r.files) == ("剪好", 2) and os.stat(first).st_mtime_ns == before
    assert highlights.finished(TWO, place.out) == [NAMES[0], os.path.join("1杀", NAMES[1])]
    assert highlights.tidy(two_rounds, False, job) == [1, 0, 0]
    assert highlights.finished(TWO, place.out) == [os.path.join("3杀", NAMES[0]), os.path.join("1杀", NAMES[1])]


@pytest.mark.skipif(os.path.normcase("A") == "A", reason="只有 Windows 上大小写不同也是同一个文件")
def test_capitals_make_no_difference_on_windows(place):
    for f in ("Jett 3K - highlight.mp4", "op (1 of 2) - 3k.mp4", "OP (2 of 2) - 1tap.mp4"):
        with open(os.path.join(place.out, f), "wb") as g:
            g.write(b"x")
    assert highlights.finished("jett 3k", place.out) == ["Jett 3K - highlight.mp4"]
    assert highlights.finished("Op", place.out) == ["op (1 of 2) - 3k.mp4", "OP (2 of 2) - 1tap.mp4"]
    assert folders.whose(dict(name="Jett 3k", me=[]), [], {"mika": ["op", "jett 3K"]}) == "mika"


def test_settings_for_folders(tmp_path, monkeypatch):
    p = tmp_path / "local_config.json"
    monkeypatch.setattr(files, "CONFIG", str(p))
    p.write_text('{"folders": "kills", "accounts": {"a": "x 1.mp4", "b": ["y.02", "z.MP4"]}}', encoding="utf-8")
    assert files.settings() == dict(files.DEFAULTS, folders=["kills"], accounts={"a": ["x 1"], "b": ["y.02", "z"]})
    p.write_text('{"folders": ["agent"]}', encoding="utf-8")
    with pytest.raises(SystemExit, match="folders 只能写"):
        files.settings()
