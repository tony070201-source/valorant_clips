# -*- coding: utf-8 -*-
"""找录像、读本机设置，以及在会被别的软件占用的文件夹里安全地存文件。"""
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
    "output": "Highlights",         # 成品放哪儿：录像文件夹里的一个文件夹名，或者完整路径
    "store": "_scan",               # 识别结果放哪儿：这个程序旁边的一个文件夹名，或者完整路径
    "skip_words": ["teammate", "friend"],                   # 名字里带这些词的不剪（队友、朋友的）
    "timing": {},                   # 每次击杀前后留几秒，见 cutter.TIMING
    # 没改过名的录像里，哪些算高光
    "many_seconds": 0,              # 3 杀要在几秒之内连着打完才算，0 是一回合加起来就算
    "flick_degrees": 20,            # 开枪前准星甩多少度以上算甩枪
    "one_tap": True,                # 一枪爆头要不要剪
    "snipe": False,                 # 狙击枪一枪一个要不要剪
}


def settings():
    """本机设置：local_config.json 里写了的用它，没写的用默认值"""
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:
            return dict(DEFAULTS, **json.load(f))
    except FileNotFoundError:
        return dict(DEFAULTS)
    except ValueError as e:
        raise SystemExit("local_config.json 里有写错的地方：%s" % e)


def remember(**changes):
    """把窗口里选的记进 local_config.json，下次双击一直按回车就行"""
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:
            old = json.load(f)
    except FileNotFoundError:
        old = {}
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(dict(old, **changes), f, ensure_ascii=False, indent=2)


def collect(base, skip_words):
    """返回 (改过名的, 没改过名的, 朋友的)，都是完整路径"""
    named, unnamed, friends = [], [], []
    val = os.path.join(base, "Valorant")
    for folder in (val, base):
        if not os.path.isdir(folder):
            continue
        for n in os.listdir(folder):
            p, low = os.path.join(folder, n), n.lower()
            if not low.endswith(".mp4") or not os.path.isfile(p):
                continue
            if UNNAMED.search(n):
                if low.startswith("valorant"):
                    unnamed.append(p)
            elif folder == val:
                (friends if any(w.lower() in low for w in skip_words) else named).append(p)
    key = os.path.basename
    return (sorted(named, key=key, reverse=True), sorted(unnamed, key=key, reverse=True),
            sorted(friends, key=key))


def home_of(path):
    """单独一个录像属于哪个录像文件夹：成品要和别的放在一起"""
    folder = os.path.dirname(os.path.abspath(path))
    return os.path.dirname(folder) if os.path.basename(folder).lower() == "valorant" else folder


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


def move(src, dst):
    """在同一个盘里改名，被占用就等。会覆盖 dst。"""
    patiently(os.replace, src, dst)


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
    for d in (os.path.join(os.path.dirname(os.path.abspath(base)), "_valorant_clips_tmp"),
              os.path.join(out, "_tmp")):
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
