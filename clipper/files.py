# -*- coding: utf-8 -*-
"""找录像、读本机设置，以及在会被别的软件占用的文件夹里安全地存文件。"""
import csv
import json
import os
import re
import shutil
import time

UNNAMED = re.compile(r"\d{4}[.-]\d\d[.-]\d\d\s+(- )?\d\d[.-]\d\d[.-]\d\d")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "local_config.json")            # 只留在自己电脑上，不进仓库

DEFAULTS = {
    "captures": None,               # 录像所在的文件夹，不写就用这个程序所在文件夹的上一层
    "more_captures": [],            # 别的文件夹里也有录像的话写在这里，比如 ["E:/captures"]，成品还是放在一起
    "output": "Highlights",         # 成品放哪儿：录像文件夹里的一个文件夹名，或者完整路径
    "store": "_scan",               # 识别结果放哪儿：这个程序旁边的一个文件夹名，或者完整路径
    "skip_words": ["teammate", "friend"],                   # 名字里带这些词的不剪（队友、朋友的，或者哪个录像不想剪）
    "folders": [],                  # 成品怎么分文件夹：["account", "kills"] 是先按哪个帐号打的、里面再按几杀；空的就都放在一起
    "accounts": {},                 # 看不出、认错了是哪个帐号的，写在这里：{"帐号": ["录像的名字", ...]}，见 folders.py
    "timing": {},                   # 每次击杀前后留几秒这些，见 cutter.TIMING
    # 没改过名的录像里，哪些算高光
    "plain_3k": False,              # 一回合 3 杀，但是没有甩枪、连续击杀这些的，要不要剪
    "flick_degrees": 20,            # 开枪前准星甩多少度以上，都算甩枪
    "small_flick_degrees": 10,      # 甩得没那么远，但是一两发就打死的，多少度以上算
    "one_tap": True,                # 一枪爆头要不要剪
    "snipe_points": 50,             # 狙击枪单独的击杀，难度分至少多少才剪，见 pick.difficulty
    "leftovers": False,             # 后面还有可剪的，前面回合里单独的几下（甩枪、一枪爆头这些）还要不要；死斗没有回合，就是最后一下以前的那些
}


def settings():
    """本机设置：local_config.json 里写了的用它，没写的用默认值"""
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:
            conf = dict(DEFAULTS, **json.load(f))
    except FileNotFoundError:
        return dict(DEFAULTS)
    except ValueError as e:
        raise SystemExit("local_config.json 里有写错的地方：%s" % e)
    for k in ("more_captures", "skip_words", "folders"):
        conf[k] = [conf[k]] if isinstance(conf[k], str) else conf[k]        # 只有一个时，忘了写方括号也行
    conf["accounts"] = {k: [re.sub(r"(?i)\.mp4$", "", n) for n in ([v] if isinstance(v, str) else v)]
                        for k, v in conf["accounts"].items()}
    if not set(conf["folders"]) <= {"account", "kills"}:
        raise SystemExit('local_config.json 里的 folders 只能写 "account" 和 "kills"')
    return conf


def given(store):
    """用脚本批量起的名字，写在 store 里的 names.csv：第一行是标题，下面一行一个录像，原来的名字、现在的名字。没有就是空的"""
    try:
        with open(os.path.join(store, "names.csv"), encoding="utf-8-sig", errors="replace", newline="") as f:
            return {r[1].strip().lower() for r in list(csv.reader(f))[1:] if len(r) > 1}
    except FileNotFoundError:
        return set()


def automatic(name, scripted=()):
    """这个文件名是不是自己起的：录像软件起的（里面有日期和时间）、脚本起的（在 given() 里）都不是，要从录像里挑高光"""
    return bool(UNNAMED.search(name)) or re.sub(r"\.mp4$", "", name.lower()) in scripted


def collect(bases, skip_words, scripted=()):
    """bases 是放录像的几个文件夹，scripted 是 given()。返回 (改过名的, 没改过名的, 名字里有 skip_words 的)，都是完整路径。
    同一个录像几个文件夹里都有，只算第一个。"""
    named, unnamed, skipped, seen = [], [], [], set()
    for folder in [os.path.join(b, sub) for b in bases for sub in ("Valorant", "")]:
        for n in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
            p, low, raw = os.path.join(folder, n), n.lower(), automatic(n, scripted)
            if not low.endswith(".mp4") or not os.path.isfile(p) or low in seen:
                continue
            if not low.startswith("valorant") if raw else os.path.basename(folder) != "Valorant":
                continue                                    # 别的游戏的
            seen.add(low)
            (skipped if any(w.lower() in low for w in skip_words) else unnamed if raw else named).append(p)
    key = os.path.basename
    return (sorted(named, key=key, reverse=True), sorted(unnamed, key=key, reverse=True),
            sorted(skipped, key=key))


def home_of(path, conf):
    """单独一个录像属于哪个录像文件夹：成品要和别的放在一起"""
    folder = os.path.dirname(os.path.abspath(path))
    home = os.path.dirname(folder) if os.path.basename(folder).lower() == "valorant" else folder
    more = [os.path.normcase(os.path.abspath(m)) for m in conf["more_captures"]]
    return os.path.abspath(conf["captures"]) if conf["captures"] and os.path.normcase(home) in more else home


def patiently(action, *args, seconds=30):
    """文件刚写完时，网盘同步、杀毒软件或资源管理器常常会占住它一小会儿。
    被占用就等一下再试，等得越来越久；超过 seconds 秒还不行才报错。"""
    wait, stop_at = .1, time.monotonic() + seconds
    while True:
        try:
            return action(*args)
        except PermissionError:                 # Windows 上的 WinError 5 和 32 都是它
            if time.monotonic() + wait > stop_at:
                raise
            time.sleep(wait)
            wait = min(wait * 2, 4)


def only_one(path):
    """同一时间只让一个在跑，不然会互相清掉临时文件。
    返回一个打开的文件，关掉它（或者程序结束）就放开；已经有一个在跑时返回 None"""
    f = open(path, "a")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def move(src, dst, seconds=30):
    """在同一个盘里改名，被占用就等。会覆盖 dst，还没有的文件夹会先建好。"""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    patiently(os.replace, src, dst, seconds=seconds)


def remove(path):
    """删掉自己的临时文件，删不掉也不报错（不能盖住前面真正的错误）"""
    try:
        patiently(os.remove, path, seconds=5)
    except OSError:
        pass


def workdir(base, out):
    """放临时文件的地方。

    录像文件夹如果被网盘同步，里面任何新文件（子文件夹里的也算）都会马上被网盘打开，
    改名就会失败。所以放在录像文件夹旁边、同一个盘上；不行才退回 out 里面。"""
    same = os.stat(out).st_dev
    for d in (os.path.dirname(os.path.abspath(base)), out):
        d = os.path.join(d, "_valorant_clips_tmp")   # 用完整个删掉，所以要叫一个别人不会用的名字
        try:
            os.makedirs(d, exist_ok=True)
            if os.stat(d).st_dev == same:            # 同一个盘才能直接改名过去
                for n in os.listdir(d):              # 上次中途关掉留下的
                    p = os.path.join(d, n)
                    if n.endswith((".part", ".list")):
                        remove(p)
                    elif re.fullmatch("[0-9a-f]{32}", n):
                        shutil.rmtree(p, ignore_errors=True)
                return d
        except OSError:
            continue
    raise RuntimeError("没有地方放临时文件")
