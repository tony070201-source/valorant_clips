# -*- coding: utf-8 -*-
"""一个录像里挑哪些剪。

改过名的录像：名字写了几杀就找那一回合，没写就取最后有击杀的那一回合。
没改过名的录像：一回合 3 杀以上、大幅度甩枪、一枪爆头（one tap），可以同时有好几处。
后两种往往只有一杀，剪得很短。标准都可以在 local_config.json 里改，见 files.DEFAULTS。
"""
from collections import namedtuple

from .rounds import choose, count, hint, split_rounds

MANY = 3                  # 一回合几杀以上算高光
SNIPERS = {"operator", "marshal", "outlaw", "tour de force"}
NOT_TAPS = SNIPERS | {"bucky", "judge", "shorty", "knife", "overdrive", ""}     # 本来就是一枪一个，或者不是枪

# 要剪的一处：kind 是 4k / flick / 1tap / snipe，short 是只留很短一段
Scene = namedtuple("Scene", "kind kills short")


def many(group, seconds):
    """这一回合有没有 3 杀以上。seconds 不是 0 时，还要有 3 杀是在这么多秒之内连着打完的"""
    t = [k.time for k in group]
    return count(group) >= MANY and (not seconds or any(b - a <= seconds for a, b in zip(t, t[MANY - 1:])))


def flick(k, degrees):
    """开枪前三分之一秒里，准星甩了至少 degrees 度，而且最快的时候 0.1 秒就能甩这么远。
    扫射一串才打中的不算；看不清哪一枪打中的也不算，因为不知道甩的时候是不是已经打完了。"""
    return bool(k.move and k.move.degrees >= degrees and k.move.speed >= 10 * degrees and 1 <= k.move.fired <= 3)


def one_tap(k):
    """这一次开火只用了一发，而且是爆头。狙、霰弹枪和刀不算。"""
    return bool(k.move and k.headshot and k.move.fired == 1 and k.gun not in NOT_TAPS)


def snipe(k):
    """狙击枪一枪一个。开了镜常常看不见子弹数，看不清的也算"""
    return bool(k.gun in SNIPERS and (not k.move or k.move.fired <= 1))


def scenes(name, named, kills, changes, conf):
    """返回 [Scene]，按时间排好"""
    kills = [k for k in kills if not k.early]                 # 录像开头就在的，击杀本身没录到
    groups = split_rounds(kills, changes)
    if named:
        best = choose(groups, hint(name))
        return [Scene("%dk" % count(best), best, False)] if best else []
    out = []
    for g in groups:
        if many(g, conf["many_seconds"]):
            out.append(Scene("%dk" % count(g), g, False))
            continue
        for k in g:
            if flick(k, conf["flick_degrees"]):
                out.append(Scene("flick", [k], True))
            elif conf["one_tap"] and one_tap(k):
                out.append(Scene("1tap", [k], True))
            elif conf["snipe"] and snipe(k):
                out.append(Scene("snipe", [k], True))
    return out


def label(found):
    """给成品起名用：4k + flick + 1tap，同样的只写一次"""
    seen = []
    for s in sorted(found, key=lambda s: (s.short, -count(s.kills), s.kind)):
        if s.kind not in seen:
            seen.append(s.kind)
    return " + ".join(seen)
