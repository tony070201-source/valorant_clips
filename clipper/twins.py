# -*- coding: utf-8 -*-
"""同一段存了好几遍的录像（连着按了几下保存，或者两个软件都录到了）：只剪一份。

两个录像是同一段，要两样都对得上：
  1. 都录到的那段时间里，每一次击杀都一样：武器、爆头、穿墙、那条提示的宽窄（由双方名字的长短决定）；
  2. 照存盘时间算，两个录像开始的时间差多少，击杀的时间也正好差多少。
碰巧有一两杀很像的，第二样差得很远。
"""
from collections import namedtuple

CLOCK = 10.0        # 存盘时间最多差几秒。真的都在 6 秒以内，碰巧像的差一分钟以上
BOTH = 10.0         # 至少有这么多秒是两个都录到的

# 一个录像会剪出什么：result 是识别结果，saved 是存盘时间，named 是改过名的，done 是以前就剪好了，
# failed 是上次没剪成，times 是成品里那几杀的时间
Clip = namedtuple("Clip", "result saved named done failed times")


def same_kill(a, b):
    return (a["gun"], a["headshot"], a["wall"]) == (b["gun"], b["headshot"], b["wall"]) and \
        all(abs(x - y) <= 2 for x, y in zip(a["place"], b["place"]))


def shift(a, b, late):
    """a、b 是两个识别结果，late 是照存盘时间算 a 比 b 晚几秒开始录。
    返回同一次击杀在 b 里比在 a 里晚几秒，应该和 late 差不多；不是同一段返回 None"""
    ka, kb = ([k for k in r["kills"] if not k["early"]] for r in (a, b))
    for x, y in ((x, y) for x in ka for y in kb if same_kill(x, y)):
        off = y["t"] - x["t"]
        lo = max(a["start"], b["start"] - off) + .5           # 两个都录到的那段时间，两头各让半秒
        hi = min(a["info"]["end"], b["info"]["end"] - off) - .5
        if abs(off - late) > CLOCK or hi - lo < BOTH:
            continue
        ia, ib = [k for k in ka if lo <= k["t"] <= hi], [k for k in kb if lo <= k["t"] - off <= hi]
        if ia and len(ia) == len(ib) and all(
                same_kill(p, q) and abs(q["t"] - off - p["t"]) < .3 for p, q in zip(ia, ib)):
            return off
    return None


def covers(a, b):
    """a 和 b 是同一段，而且 b 的成品里有的，a 的成品里都有"""
    late = (b.saved - b.result["info"]["end"]) - (a.saved - a.result["info"]["end"])    # b 比 a 晚几秒开始录
    off = shift(b.result, a.result, late)
    return off is not None and all(any(abs(t + off - u) < 1 for u in a.times) for t in b.times)


def spare(clips):
    """返回 {多余的那个的名字: 留下的那个的名字}。改过名的都留；没改名的，留最新的那一个，上次没剪成的往后排。
    甩死一个存了一次，下一回合又存了一次，新的成品里没有那一枪的，旧的就不算多余。"""
    kept, out = [], {}
    for c in sorted(clips, key=lambda c: (c.done, not c.failed, c.named, c.saved, c.result["name"]), reverse=True):
        better = next((k for k in kept if covers(k, c)), None) if not (c.done or c.named) else None
        if better:
            out[c.result["name"]] = better.result["name"]
        else:
            kept.append(c)
    return out
