# -*- coding: utf-8 -*-
"""找录像、读本机设置，以及在会被别的软件占用的文件夹里安全地存文件。"""
import json
import os
import re
import time

UNNAMED = re.compile(r"\d{4}[.-]\d\d[.-]\d\d\s+(- )?\d\d[.-]\d\d[.-]\d\d")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def settings():
    """本机设置 local_config.json，只留在自己电脑上，不进仓库。没有就用默认值。

    captures    录像所在的文件夹
    skip_words  名字里带这些词的录像不剪（队友、朋友的）"""
    out = {"captures": None, "skip_words": ["teammate", "friend"]}
    try:
        with open(os.path.join(ROOT, "local_config.json"), encoding="utf-8-sig") as f:
            out.update(json.load(f))
    except FileNotFoundError:
        pass
    return out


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
                    if n.endswith((".part", ".list")):
                        remove(os.path.join(d, n))
                return d
        except OSError:
            continue
    raise RuntimeError("没有地方放临时文件")
