# -*- coding: utf-8 -*-
"""成品分文件夹放：按是哪个帐号打的、按有几杀。local_config.json 的 folders 里写了才分。

帐号看击杀提示里自己的名字。不认字，只看和见过的像不像：见过的都在 store 里的 accounts.txt，一个名字一个图案，
直接就看得出写的是什么。上面方括号里的是文件夹的名字，可以随便改，几个名字写成一样的就放在一起。
游戏里开了隐藏名字的，提示里只写 Me，看不出是哪个帐号，在 local_config.json 的 accounts 里写明；认错了的也写在那里。
"""
import os
import re

import numpy as np

from . import scan, shapes
from .killfeed import OWN
from .rounds import count, said

SKIP, GAP = 8, 8             # 前 8 列是头像的边；最后一个字以后空出 8 列，再往右就是武器了
TOP, BOTTOM = 4, 22          # 字在这几行里，上下都是黑的
SURE = .52                   # 多像才算同一个名字。487 个录像两两比过：同一个名字最低 .60，不同的最高 .44
NEW = "帐号 %d"              # 没见过的先这么叫
ABOUT = """这里是击杀提示里见过的名字，程序靠它们看出一个录像是哪个帐号打的。
方括号里的是放成品的文件夹的名字，可以随便改，几个名字写成一样的就放在一起。图案不要动。
改了以后，已经建好的文件夹也要自己改成一样的名字。
"""


def ends(name):
    """最后一个字到第几列为止。一列里只亮了一点的不是字，是后面的画面"""
    x = 0
    for c in np.flatnonzero((name[TOP:BOTTOM, SKIP:] > .28).sum(0) > 1):
        if c - x > GAP:
            break
        x = c + 1
    return SKIP + x


def on(a, b):
    """b 里的字盖到 a 上有多像，上下左右错开一两格也行"""
    wide, best = ends(b), 0.0
    b = shapes.unit(b[TOP:BOTTOM, SKIP:wide].ravel())
    for y in (-1, 0, 1):
        for x in range(-2, 3):
            v = a[TOP + y:BOTTOM + y, SKIP + x:wide + x].ravel()
            v = v - v.mean()
            best = max(best, float(v @ b / (np.linalg.norm(v) + .7)))
    return best


def alike(a, b):
    """两个样子有多像。长短差得多的就不是同一个名字；短的盖到长的上面，多出来的那一点看不见，所以反过来也要像"""
    return min(on(a, b), on(b, a)) if abs(ends(a) - ends(b)) <= 4 else 0.0


def whole(a):
    """都放成 24 行、一样宽，右边多空两列，错开着比的时候用。多了的不要：accounts.txt 可能改坏了一点"""
    out = np.zeros((24, OWN[1] - OWN[0] + 2), np.float32)
    a = a[:24, :OWN[1] - OWN[0]]
    out[:a.shape[0], :a.shape[1]] = a
    return out


def picture(r):
    """识别结果里存的名字的样子，看不清的是 None"""
    a = whole(shapes.parse(r["me"]))
    return a if ends(a) > SKIP else None


def known(store):
    """见过的名字：[(文件夹的名字, 图案)]。图案改坏了、上面已经没有字的不要"""
    path = os.path.join(store, "accounts.txt")
    names = [(name, whole(a)) for name, a in shapes.read(path)] if os.path.exists(path) else []
    return [(name, a) for name, a in names if ends(a) > SKIP]


def whose(r, names, accounts):
    """这个录像是哪个帐号打的，也就是文件夹叫什么。没见过的是 None，看不清名字的是空的"""
    for account, recordings in accounts.items():
        if os.path.normcase(r["name"]) in map(os.path.normcase, recordings):
            return account
    seen = picture(r)
    if seen is None:
        return ""
    like, account = max([(alike(seen, a), name) for name, a in names] or [(0, "")])
    return account if like >= SURE else None


def meet(recordings, store, accounts, taken=()):
    """没见过的名字先起一个，记到 accounts.txt 里。recordings 是录像的路径，taken 是已经有的文件夹。返回新起的几个名字。
    剪的时候几个进程一起干，会各起各的，所以要在那以前做"""
    names, new = known(store), []
    for path in recordings:
        r = scan.stored(path, store)
        if r and whose(r, names, accounts) is None:
            seen, numbers = picture(r), [int(n[3:]) for n in [*taken, *(n for n, _ in names)] if re.fullmatch(r"帐号 \d+", n)]
            new.append(NEW % (max(numbers, default=0) + 1))
            names.append((new[-1], seen))
    if new:
        path = os.path.join(store, "accounts.txt")
        text = "" if os.path.exists(path) else ABOUT
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "".join("\n[%s]\n%s\n" % (n, "\n".join(shapes.draw(a[:, :ends(a)]))) for n, a in names[-len(new):]))
    return new


def place(r, named, found, only, names, conf):
    """一个成品放哪个文件夹，从成品文件夹算起，不分就是空的。found 是里面的几处高光，only：这个录像只剪出这一个"""
    def account():
        """有的字、有的名字 Windows 不让用"""
        name = re.sub(r'[\x00-\x1f\\/:*?"<>|]', "_", whose(r, names, conf["accounts"]) or "没认出帐号").strip(" .") or "_"
        return re.sub(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(?=\.|$)", r"\1_", name)

    def kills():
        """片子里有几杀。改过名的、只剪出一个的，名字里写得更多就听名字的：有时候那一杀游戏算成了助攻。
        名字里写了几个数的（almost ace 4k），听够得着的里面最少的那个"""
        n = max(sum(count(s.kills) for s in found), 1)
        return "%d杀" % min([x for x in said(r["name"]) if x >= n and named and only], default=n)
    return os.path.join("", *[dict(account=account, kills=kills)[x]() for x in conf["folders"]])
