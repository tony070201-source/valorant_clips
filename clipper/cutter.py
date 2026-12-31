# -*- coding: utf-8 -*-
"""剪：定剪切点，原画质拼接，再检查成品。"""
import os
import uuid

import numpy as np

from . import files, reader
from .ffmpeg import run
from .rounds import decided, died

# 默认留几秒，可以在 local_config.json 里改
TIMING = {
    "before": 6.0,         # 每次击杀前
    "after": 5.5,          # 每次击杀后
    "last": 6.0,           # 最后一杀后面。活着打完这一回合的，留到下一回合开始以前，不看这个
    "join": 10.0,          # 两次击杀隔不到这么多秒，中间一直连着；隔得更久就把中间剪掉
    "rest": 2.0,           # 中间剪掉的，前后没在打的不留：打完（那时击杀的图标刚好消失）和下次开打以前，各留几秒
    "clutch_join": 20.0,   # 残局（自己这边只剩自己）有东西看，隔到这么多秒也连着
    "clutch_stay": 25.0,   # 残局里中间一直守在同一个地方等人的，隔到这么多秒也连着
    "min_skip": 6.0,       # 要剪掉的中间不超过这么多秒就不剪：省不了多少时间，画面却会跳一下，看着像卡了
    "calm": 3.5,           # 剪掉中间的时候，前后各再多留最多几秒，等到平静了才剪：没在放技能，声音也停了，说话的说完了
    "fade": 0.4,           # 接口、结尾还是很响的：声音用几秒弱下去，接口那里再快一点起来（见 fade.py）。0 就是不要
    "died": 3.5,           # 杀完以后自己死了：死后再留几秒就停，后面是队友的视角
    "won": 4.0,            # 杀完几秒以内就赢了的，自己死了也留到赢
    "short_before": 3.0,   # 只有一杀的甩枪、one tap：击杀前
    "short_after": 3.0,    # 击杀后
    "talk": 5.0,           # 成品要停的时候有人说到一半，或者还很响（比如还在开枪）：最多再等几秒，让他说完、等声音小下来
}

# 找平静的时候：低到多少分贝算静下来了（见 voice.listen）；多看一秒走路，要能再静几分贝才值得；
# 技能放到一半、话说到一半，和再响几分贝一样不好；弹换到一半也不好，可是没那么要紧
QUIET, WORTH, HALFWAY, RELOADING = -22, 3, 30, 10
LOUD = -15      # 接口和结尾有这么响，声音才要渐弱
SUDDEN, SOFT = -6, -12      # 整个成品停的时候比前一个还响，渐弱也还是像突然断掉的：往后放到比后一个还轻
FLASH = 1.0     # 为了等声音小下来放进下一回合的，至少放这么久：只闪一下别的画面，看着像剪坏了

MORE = 2.0      # 拼接时每段多读几秒。ffmpeg 读 mp4 时，画面和声音前后最多差 1 秒
APART = 20.0    # 拼接时先把两段隔开几秒，多读的才不会和下一段混在一起


def broken_between(end, start, damaged):
    """从 end 到 start 之间是不是有一段画面是坏的"""
    return any(end <= x + .1 and y - .1 <= start for x, y in damaged)


def rest(a, b, fired, t):
    """a、b 是前后两杀，中间要剪掉。返回剪掉的是从几秒到几秒。

    本来是杀完留 t["after"] 秒、下一杀以前留 t["before"] 秒。这里面只是在走路的那一截也不要：
    打完再过 t["rest"] 秒就剪，下次开打以前 t["rest"] 秒接上；一口气打的，从第一枪起都算。
    fired 是自己在开枪的几段 [(从, 到)]。这一杀前后没看到开枪的（用刀、放技能，或者子弹数看不清），
    不知道什么时候开打，照本来的留。"""
    fights = []
    for x, y in fired:                                      # 隔不久的几枪是一口气打的
        if fights and x - fights[-1][1] <= t["rest"]:
            fights[-1][1] = max(y, fights[-1][1])
        else:
            fights.append([x, y])
    stop, go = a + t["after"], b - t["before"]
    here = [y for x, y in fights if y > a - 1.5 and x < a + t["after"]]
    there = [x for x, y in fights if y > b - t["before"] and x < b + .1]
    early = min(b, max([a] + here) + t["rest"]) if here else stop
    late = max(a, min(there) - t["rest"]) if there else go
    if go - stop <= t["min_skip"] and any(x < late and y > early for x, y in fights):
        return stop, go                                     # 隔得不算久，中间还在打别人：不剪
    return early, late


def ending(last, t, rounds, deaths, won):
    """最后一杀以后留到第几秒；那时有人说到一半的，最晚等到第几秒。返回 (几秒, 几秒)，没有限制的是 inf。

    活着打完这一回合的，留到下一回合开始以前的最后一张画面；没看到怎么结束的，留 t["last"] 秒。
    自己死了的，再往后是队友的视角，死后 t["died"] 秒就停；死得太晚的，不等到他死。
    死了，可是刚杀完几秒就赢了的，留到看得清赢了，最晚等到下一回合开始以前。"""
    over, until = decided(last, rounds)
    dead = died(last, decided(last, rounds, np.inf)[0], deaths, won)                        # 过了很久才赢的，赢了以后才死也不算死
    stop = max([last + t["last"]] + [over + 3.5] * (over < np.inf))
    if dead is None:
        return stop if over == np.inf else max(until, last + 1), np.inf
    if over in won and over <= last + t["won"]:
        return stop, until
    late = dead + t["died"]
    return late if dead <= last + t["join"] else min(stop, late), late                      # 死得不太晚的，把怎么死的也放完


def said(b, t, talk, rounds, late):
    """本来停在 b，那时有人正说到一半：等他说完，最多再等 t["talk"] 秒，也不晚过 late（见 ending）。
    换回合的时候最后一个字已经说完、只剩一点尾音的，就停在那里；说进了下一回合的，至少放 FLASH 秒，不要只闪一下，
    多等一点也没关系，到那时又有人在说话的，也等他说完。那个人要是说个不停，前一个人又说了大半，就停在前一个人说完的时候：
    往回挑地方（见 settle）会把已经说完的那句切断，不如只闪一下。talk 是有人在说话的几段 [(从, 到)]，每一段最后都多留了 0.2 秒"""
    def finished(k):
        return next((y for x, y in talk if x < k < y), k)
    over, most = finished(b), b + t["talk"]
    stop = min(over, most)
    for until in rounds.values():
        if b <= until < stop:
            shown = until + FLASH
            endless = finished(shown) > max(shown, most) and b + t["talk"] / 2 < over < shown
            stop = until if over - until < .3 else over if endless else max(min(finished(shown), most), shown)
            break
    return max(b, min(stop, late))


def unbroken(whole, kills, damaged, rounds):
    """从头到尾都要留着的几段（比如一整个技能），头尾各多留一秒，不过里面最后一杀的下一回合不要。
    坏画面还是要绕开，边上剩下的零头不到两秒就不要了，最后一杀以后断开了的也不接着放"""
    out = []
    for x, y in whole:
        last = max((k for k in kills if k <= y + 1), default=x)
        out.append([x - 1, min([y + 1] + [max(until, last + 1) for until in rounds.values() if last < until + .5])])
    for x, y in damaged:
        out = [p for a, b in out for p in ([a, min(b, x)], [max(a, y), b]) if p[1] - p[0] > 2 and p[0] < kills[-1]]
    return out


def heard(loud, k, ending):
    """剪在第 k 秒，听得到的那一边有多响：停下来的看前面 0.3 秒，接上的看后面 0.3 秒"""
    i = int(np.ceil(k * 10)) if ending else int(k * 10)
    return max(loud[max(i - 3, 0):i] if ending else loud[i:i + 3], default=QUIET)


def ends_at(loud, k):
    """整个成品停在第 k 秒，最后 0.3 秒有多响。停下来以后才响起来的，成品里听不到，不算"""
    return heard(loud, round(float(k), 1), True)


def noisy(segs, loud):
    """留下的几段里，哪些接口还是很响，最后是整个成品的结尾。返回的是在成品的第几秒"""
    out, at = [], 0.0
    for i, (a, b) in enumerate(segs, 1):
        at += b - a
        if max([heard(loud, b, True)] + [heard(loud, c, False) for c, _ in segs[i:i + 1]]) > LOUD:
            out.append(at)
    return out


def settle(b, stop, t, most, loud, talk, rounds):
    """整个成品停在第 b 秒，可是那时还很响（比如还在开枪），或者等了 t["talk"] 秒，那个人还没说完。返回改成停在第几秒，最晚 most。

    都从本来要停的第 stop 秒往后找，不要太晚，也不要在下一回合里只闪一下。说个不停的，在后一半时间里挑一个安静一点的地方。
    很响的，找一个静下来了、也没有人话说到一半的时候，找不到就还是 b；响的是有人说话、正好说完了的，不用找。"""
    def halfway(k):
        return any(x < k < y for x, y in talk)

    def finished(k):
        """有人说到第 k 秒说完了，后面也静下来了"""
        return heard(loud, np.ceil(k * 10) / 10, False) <= SUDDEN
    on = b >= stop + t["talk"] - .01 and halfway(b)
    if not on and (ends_at(loud, b) <= SUDDEN or any(abs(y - b) < .31 and finished(max(y, b)) for _, y in talk)):
        return b
    first = stop + t["talk"] / 2 if on else stop
    places = [first] + [k / 10 for k in range(int(np.ceil(first * 10)), int(most * 10) + 1)]
    places = [k for k in places if k <= most and (on or ends_at(loud, k) <= SOFT and not halfway(k)) and
              not any(until < k < until + FLASH for until in rounds.values())]
    return min(places, key=lambda k: max(ends_at(loud, k) - QUIET, 0) + WORTH * (k - stop), default=b)


def calm(stop, go, t, keys, loud, middle, kills, deaths):
    """中间要剪掉从 stop 到 go。两头都挪到平静的时候：声音停了，没在放技能，有人在说话的说完了，
    又挪得不远，最多多留 t["calm"] 秒。
    剪在哪里都不平静、中间又没多长的，就不剪了；中间自己死过的一定剪，那是在等重生，或者是队友的视角。
    提前剪的最多早半秒，也不会早过到那次击杀的一半；自己死了的不多等。死的那一下没剪掉、放在后一段里的，不算。
    loud 是每 0.1 秒有多响；middle 是 [(剪在里面和再响几分贝一样不好, 哪几段 [(从, 到)])]。返回新的 (stop, go)，不剪的两个一样"""
    def places(at, first, last, ending):
        for k in (float(k) for k in keys if first <= k <= last):
            yield max(heard(loud, k, ending) - QUIET, 0) + WORTH * abs(k - at) + sum(
                bad for bad, spans in middle if any(x < k < y for x, y in spans)), k
    last, first = max((k for k in kills if k <= stop), default=stop), min((k for k in kills if k >= go), default=go)
    late = min([stop + t["calm"]] + [max(d + t["died"], stop) for d in deaths if d > last - .5])
    gone = any(last - .5 < d < go for d in deaths)
    starts = list(places(go, go - t["calm"], min(go + .5, (go + first) / 2), False))
    bad, x, y = min(((p + q, x, y) for p, x in places(stop, max(stop - .5, (stop + last) / 2), late, True)
                     for q, y in starts if y - x > t["min_skip"]), default=(0, stop, go))
    return (x, y) if gone or bad < WORTH * (go - stop) else (go, go)


def around(kills, t, short, rounds, damaged, deaths=(), won=(), fired=(), whole=(), back={}):
    """一处高光（几次击杀的时间）要留下的几段 [[从, 到]]，还没对齐关键帧。
    死了又活过来才打死的（back 里有），从死的那一下算起，不从击杀算：死以前也留几秒，看得到是怎么死的、怎么活过来的"""
    if not kills:
        return []
    last, begins = kills[-1], [back.get(k, k) for k in kills]
    before, after = (t["short_before"], t["short_after"]) if short else (t["before"], t["after"])
    segs = []
    for i, (k, begin) in enumerate(zip(kills, begins)):
        a, b = begin - before, k + after
        if i and begin - kills[i - 1] > t["join"]:
            a = rest(kills[i - 1], begin, fired, t)[1]
        if k == last:
            b = min(b, max(decided(k, rounds)[1], k + 1)) if short else ending(k, t, rounds, deaths, won)[0]
        elif begins[i + 1] - k > t["join"]:
            b = rest(k, begins[i + 1], fired, t)[0]
        for x, y in damaged:
            if y <= k:
                a = max(a, y)
            elif x >= k:
                b = min(b, x)
        if segs and begin - kills[i - 1] <= t["join"] and not broken_between(segs[-1][1], a, damaged):
            segs[-1][1] = b                                # 到哪儿停看后面这一杀：刚打完就死了的，比前一杀该留的还早
        else:
            segs.append([a, b])
    return segs + unbroken(whole, kills, damaged, rounds)


def segments(scenes, keys, end, rounds={}, damaged=(), timing=TIMING, deaths=(), won=(), fired=(), talk=(), loud=(), cast=(),
             reloads=(), back={}):
    """把要剪的几处变成要留下的几段 [[从, 到]]，头尾落在关键帧上。
    scenes: [(几次击杀的时间, 是不是短的, 从头到尾不能剪断的几段)]，最后一样可以不写；
    keys 是可以下刀的关键帧；rounds 是每一回合 {什么时候分出输赢: 画面到第几秒为止还是这一回合的}，won 是其中自己赢的；
    damaged 是画面坏掉的几段，绕开；deaths 是自己什么时候死的；fired 是自己在开枪的几段；talk 是有人在说话的几段；
    loud 是每 0.1 秒有多响，cast 是在放技能的几段，reloads 是在换弹的几段；back 见 rounds.comebacks。"""
    if not len(keys):
        return []
    scenes = [([k for k in kills if not any(x < k < y for x, y in damaged)], *more) for kills, *more in scenes]       # 坏画面里的没法剪
    rough = sorted(s for kills, short, *whole in scenes
                   for s in around(kills, timing, short, rounds, damaged, deaths, won, fired, *whole, back=back))
    segs = []
    for a, b in rough:                                      # 几处挨在一起、有重叠的并成一段
        if segs and a <= segs[-1][1]:
            segs[-1][1] = max(b, segs[-1][1])
        else:
            segs.append([a, b])
    for left, right in zip(segs, segs[1:]):                 # 中间剪掉的，两头挪到平静的时候。中间是坏画面的不动
        if timing["calm"] and right[0] - left[1] > timing["min_skip"] and not broken_between(left[1], right[0], damaged):
            left[1], right[0] = calm(left[1], right[0], timing, keys, loud, [(HALFWAY, cast), (HALFWAY, talk), (RELOADING, reloads)],
                                     [k for ks, *_ in scenes for k in ks], deaths)
    outside = list(damaged) + [(until, until + timing["talk"] + 3) for until in rounds.values()]
    if segs:                                                # 整个成品的结尾，不管是怎么定的，都等人说完。坏画面不能碰
        stop, late = segs[-1][1], ending(max(k for ks, *_ in scenes for k in ks), timing, rounds, deaths, won)[1]
        segs[-1][1] = min([said(stop, timing, talk, rounds, late)] + [x for x, _ in damaged if x >= stop])
        outside += [(min(stop + timing["talk"], late + .5), np.inf)]                                       # 自己死了的，为了对齐关键帧也最多多放半秒
        outside += [(x, y) for x, y in talk if x >= segs[-1][1]]                                           # 停下来以后才开口的，不要带进来半个字
    keys, out = np.asarray(keys), []
    for i, (want, b) in enumerate(segs, 1):
        want = max(want, keys[0])
        a = float(keys[keys <= want + 1e-6][-1])            # 起点必须落在关键帧上
        if broken_between(a, want, damaged):                # 往前找的时候跨过了坏画面：改成往后找
            a = float(next(iter(keys[keys > want]), end))
        b = min(b, end)
        nxt = keys[keys >= b]
        if len(nxt) and nxt[0] - b <= 2.2 and not any(max(b, x) < min(nxt[0], y) for x, y in outside) and (
                i < len(segs) or ends_at(loud, nxt[0]) <= SUDDEN):
            b = float(nxt[0])                               # 终点也尽量落在关键帧上，接口更干净，但不能碰到坏画面、下一回合和下一句话，也不能多等到正响的时候
        if i == len(segs):
            most = min([stop + timing["talk"], late, end] + [x for x, _ in damaged if x >= stop])
            b = settle(b, stop, timing, most, loud, talk, rounds)
        if out and a <= out[-1][1] + timing["min_skip"] and not broken_between(out[-1][1], a, damaged):
            out[-1][1] = max(b, out[-1][1])
        elif b - a > .8:
            out.append([a, b])
    return out


def only_inside(segs, ins, outs, starts):
    """拼接时多读了一些，只留下每段里面的：给画面、声音各一串 ffmpeg 的 bitstream filter。
    starts 是每段从第几秒开始排，段和段之间隔着 APART 秒，扔完再合上。"""
    picture, sound, back = [], [], ["0"]
    for (a, b), x, y, s in zip(segs, ins, outs, starts):
        far, shown = APART / 2, s + a - x - .001              # shown: 这一段第一张画面排在第几秒
        picture.append("between(dts*tb,%.6f,%.6f)" % (s - far + MORE, s - .002))             # 有的录像会从更早的关键帧读起
        picture.append("between(dts*tb,%.6f,%.6f)" % (s + y - x - .0015, s + y - x + far))
        sound.append("between((pts+d/2)*tb,%.6f,%.6f)" % (shown - far + MORE, shown))
        sound.append("between((pts+d/2)*tb,%.6f,%.6f)" % (shown + b - a, shown + b - a + far - MORE))
        if s:
            back.append("gte(DTS*TB,%.6f)" % (s - far))
    move = "setts=pts='PTS-round(%g/TB)*(%s)':dts='DTS-round(%g/TB)*(%s)'" % ((APART, "+".join(back)) * 2)
    return ["noise=amount=0:drop='%s',%s" % ("+".join(x), move) for x in (picture, sound)]


def cut(path, segs, dst, keys, dts, work, approve=lambda clip: None):
    """原画质拼接：不解码、不重新编码。

    切点用解码时间算，并把每段的显示时间首尾对齐，接口处不重叠、不卡顿。
    录像里同一刻的画面和声音不存在一起，前后能差到 1 秒。读到切点就停的话，存在后面的那一路会少掉
    最后一截：接口处画面停一下，或者结尾没了声音。所以每段多读一点，再把切点以外的扔掉。
    先写到 work 文件夹（不在网盘同步范围内），approve(文件) 看过没报错，才改成正式的名字放过去：
    中途关掉、检查没通过，都不会留下一个看着像剪好了的。"""
    keys, dts = np.asarray(keys), np.asarray(dts)

    def dec(t):
        i = int(np.abs(keys - t).argmin())
        return float(t - (keys[i] - dts[i]))
    ins = [max(dec(a), 0.0) for a, _ in segs]
    outs = [dec(b) for _, b in segs]
    if not segs or any(y - x < .1 for x, y in zip(ins, outs)):
        raise RuntimeError("剪切点不对：%s" % [(round(x, 2), round(y, 2)) for x, y in zip(ins, outs)])
    name = uuid.uuid4().hex
    tmp, lst = os.path.join(work, name + ".part"), os.path.join(work, name + ".list")
    q = os.path.abspath(path).replace("\\", "/").replace("'", "'\\''")
    lead = [a - x for (a, _), x in zip(segs, ins)]
    lead.append(lead[-1])
    starts = [0.0]
    try:
        with open(lst, "w", encoding="utf-8") as f:
            f.write("ffconcat version 1.0\n")
            for i, (a, b) in enumerate(segs):
                long = b - a + lead[i] - lead[i + 1] + APART
                f.write("file 'file:%s'\ninpoint %.6f\noutpoint %.6f\nduration %.6f\n" % (
                    q, ins[i] + .001, outs[i] + MORE, long))
                starts.append(starts[-1] + long)
        picture, sound = only_inside(segs, ins, outs, starts)
        rc, _, err = run(["-y", "-v", "error", "-copyts", "-f", "concat", "-safe", "0", "-i", lst,
                          "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-bsf:v", picture, "-bsf:a", sound,
                          "-avoid_negative_ts", "make_zero", "-f", "mp4", tmp], timeout=3600)
        if rc or not os.path.exists(tmp) or os.path.getsize(tmp) < 10000:
            raise RuntimeError("剪切失败: " + err.strip()[-300:])
        approve(tmp)
        files.move(tmp, dst)
    finally:
        for f in (lst, tmp):
            if os.path.exists(f):
                files.remove(f)


def contact_sheet(clip, segs, kills, out_jpg):
    """每次击杀截一张小图拼成一排，方便检查。返回做出来了没有。
    刚打死就截：右上角的提示已经出来了，再晚一点有时会被闪光弹挡住，什么都看不见"""
    pts, off = [.3], 0.0
    for a, b in segs:
        pts += [off + (k - a) + .35 for k in kills if a <= k <= b]
        off += b - a
    pts = (pts + [max(off - .7, .1)])[:8]
    n = len(pts)
    fc = "".join("[%d:v:0]scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:-1:-1[v%d];" % (i, i) for i in range(n))
    fc += "".join("[v%d]" % i for i in range(n)) + "xstack=inputs=%d:fill=black:layout=%s[o]" % (
        n, "|".join("%d_%d" % (480 * (i % 4), 270 * (i // 4)) for i in range(n)))
    for way in reader.ways(None, True):                         # AV1 的 CPU 解不出来，要用显卡
        args = [x for t in pts for x in [*way, "-ss", "%.2f" % min(t, max(off - .3, 0)), "-i", clip]]
        code = run(["-y", "-v", "error"] + args + ["-filter_complex", fc, "-map", "[o]", "-frames:v", "1", "-q:v", "5", out_jpg])[0]
        if code == 0 and os.path.exists(out_jpg):
            return True
    return False
