# -*- coding: utf-8 -*-
"""分回合，再挑出要剪的那一回合。"""
import re

BACK = 14.8                      # 死了以后几秒以内又打死了一个，算是活过来打死的。Clove 的大招活过来以后有 10 秒，
                                 # 从死的时候算起，看过的 11 次里最晚数到 14.6 秒


def _numbered(kills):
    """从本回合第三杀起，游戏在旁边标 III、IV、V……。按这个找出：
    哪些击杀和前一杀肯定是同一回合，哪些肯定是一个回合的第一杀。"""
    same, first = set(), set()
    for i, k in enumerate(kills):
        if k.number < 3:
            continue
        j, n = i, k.number - 1                             # 往前应该还有 n 杀，编号要对得上
        while n and j and kills[j - 1].number == (n if n >= 3 else 0):
            j, n = j - 1, n - 1
        same.update(range(j + 1, i + 1))
        if not n:
            first.add(j)
    return same, first


def apart(a, b, changes):
    """a 和后面的 b 是不是隔着一回合结束。比分变了以后 9 秒内的击杀仍算上一回合"""
    return b.time - a.time > 100 or any(a.time <= c + 9 < b.time for c in changes)


def split_rounds(kills, changes):
    """把击杀按回合分组。先信游戏标的数字，数字看不出来的再看比分"""
    counted = [k for k in kills if not k.ult]
    same, first = _numbered(counted)
    groups = []
    for i, k in enumerate(counted):
        g = groups[-1] if groups else []
        if not g:
            new = True
        elif i in same:
            new = False
        elif i in first:
            new = True
        elif not k.number:                                 # 该标数字却没标，说明换回合了
            new = len(g) >= 2 or g[-1].number > 0 or apart(g[-1], k, changes)
        else:
            new = g[-1].number >= k.number or apart(g[-1], k, changes)
        if new:
            groups.append([])
        groups[-1].append(k)
    for k in kills:                                        # 对方大招里的那些不算数，跟着最近的一杀走
        if k.ult:
            near = [(abs(k.time - x.time), i) for i, g in enumerate(groups) for x in g
                    if not apart(*sorted((k, x), key=lambda v: v.time), changes)]
            if near:
                g = groups[min(near)[1]]
                g.append(k)
                g.sort(key=lambda v: v.time)
            else:
                groups.append([k])
    return sorted(groups, key=lambda g: g[0].time)


def decided(last, rounds, seconds=15):
    """最后一杀是哪一回合的。返回 (什么时候分出输赢, 画面到第几秒为止还是这一回合的)。分出输赢以后才打死的也算；
    还要 seconds 秒以上才分出来的太久了，和没看到一样，是两个 inf。rounds 见 cutter.segments"""
    return next(((c, until) for c, until in sorted(rounds.items()) if last < until + .5 and c <= last + seconds),
                (float("inf"), float("inf")))


def died(last, over, deaths, won):
    """最后一杀以后，自己在这一回合里是什么时候死的，没死的是 None。over 见 decided，deaths、won 见 cutter.segments。
    分出输赢以后才死的不算死了，不过他一死就输了的，看着可能是比分先变"""
    return min((d for d in deaths if last - .5 < d < over + (0 if over in won else .5)), default=None)


def comebacks(times, deaths):
    """死了又活过来（比如用了 Clove 的大招），接着打死的第一个：{什么时候打死的: 自己是什么时候死的}。times 是每次击杀的时间。
    隔得更久的不算：多半是等了一阵才被队友救起来，或者已经换了回合。差不到半秒的是同时打死对方，还没活过来"""
    first = [(min((k for k in times if d + .5 < k <= d + BACK), default=None), d) for d in sorted(deaths)]
    return {k: d for k, d in first if k is not None}


def count(group):
    """这一回合录到几杀，和游戏的算法一样"""
    return sum(not k.ult for k in group)


def said(name):
    """名字里写了几杀：5k / ace。写了几个数的（4k+2k）说的是几个回合，多的在前；没写的是空的，10k 这种不算"""
    n = name.lower()
    want = [int(x) for x in re.findall(r"(?<!\d)([1-9])k\b", n)]
    if re.search(r"\bace\b", n) and max(want, default=0) < 5:
        want.append(5)
    return sorted(want, reverse=True)


def hints(name):
    """从名字里看这个片段应该有几杀。没写几杀、写了 1v4 的，当作 4"""
    return said(name) or [int(x) for x in re.findall(r"1v(\d)", name.lower())[-1:]]


def choose(groups, wants):
    """名字写了几杀 -> 找够数的那一回合，都不够就取最多的；没写几杀 -> 最后有击杀的那一回合。一样多取靠后的。
    写了几个数的，每个数找一个回合，不过后面的数要真有够数的才算。返回 [回合]，按时间排好"""
    if not groups or not wants:
        return groups[-1:]
    found = [max(reversed(groups), key=lambda g: min(count(g), wants[0]))]
    for want in wants[1:]:
        found += [g for g in groups if count(g) >= want and all(g is not x for x in found)][-1:]
    return sorted(found, key=lambda g: g[0].time)
