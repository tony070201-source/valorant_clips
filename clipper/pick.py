# -*- coding: utf-8 -*-
"""一个录像里挑哪些剪。

改过名的录像：名字写了几杀就找那一回合，没写就取最后有击杀的那一回合。
没改过名的录像：4 杀以上的回合；3 杀的回合，但光凑够数不算，里面要有甩枪、连续击杀这一类，
或者是以少打多，或者有小狙、手枪的爆头；残局；剩下的只看单独的几下：甩枪、一枪爆头、扫射转移、
一枪双杀、难打的狙。这些剪得很短。
录像存的多半是最后两分半，真正要的在最后，前面的回合是顺带录进来的：后面的回合里有可剪的，
前面的就只留整个回合都要的那几种（4 杀以上、有亮点的 3 杀、残局），单独的几下不要。
一个回合一个成品，不同的回合不接在一起。
死斗这些没有回合的，几杀连着打很平常，只要单独难打的。录像也是刚打完就存的，所以只剪最后那一下，前面的也是顺带录进来的。
改过名的也一样，除非名字里写了几杀；一下难打的都没有的，照旧剪最后那几杀。
标准都可以在 local_config.json 里改，见 files.DEFAULTS。
"""
from collections import namedtuple

from .enemy import SNIPERS
from .rounds import apart, choose, count, decided, died, hints, split_rounds

MANY = 3                         # 一回合几杀以上算高光
STAYED = .8                      # 两杀中间有这么多时间待在同一个地方，算是一直守在那里
QUICK = (2, 2.0), (3, 10.0)      # 几杀在几秒之内，算连续击杀
PISTOLS = {"ghost", "frenzy", "sheriff", "bandit", "headhunter"}
# 本来就是一枪一个的，或者不是枪。小狙（marshal）打身体，有护甲的一发打不死，要爆头，所以不在里面
NOT_TAPS = SNIPERS - {"marshal"} | {"bucky", "judge", "shorty", "knife", "overdrive", ""}

# 要剪的一处：kind 是 4k / 1v2 / flick / 1tap / transfer / collateral / snipe，short 是只留很短一段
Scene = namedtuple("Scene", "kind kills short")


# ---------------------------------------------------------------- 一次击杀
def flick(k, big, small):
    """甩枪（狙击枪另算）。甩得远的，至少 big 度，都算；近一点的，至少 small 度，要一两发就打死。
    都要够快：最快的时候 0.1 秒就能甩这么远。看不清哪一枪打中的不算，不知道甩的时候是不是已经打完了。"""
    m = k.move
    if not m or not m.fired or k.gun in SNIPERS:
        return False
    return any(m.degrees >= d and m.speed >= 10 * d and m.fired <= most for d, most in ((big, 99), (small, 2)))


def one_tap(k):
    """这一次开火只用了一发，而且是爆头。大狙、霰弹枪和刀不算。"""
    return bool(k.move and k.headshot and k.move.fired == 1 and k.gun not in NOT_TAPS)


def small_gun(k):
    """小狙和手枪的爆头：都不好打，开了几枪都算"""
    return k.headshot and k.gun in PISTOLS | {"marshal"}


def outnumbered(k):
    """打死他的时候，活着的人是对面多。4 打 5 不算：刚开始少一个人很平常"""
    mine, theirs = k.alive or (0, 0)
    return mine < theirs and (mine, theirs) != (4, 5)


def grade(value, easy, hard, most):
    """从 easy 到 hard，给 0 到 most 分"""
    return most * min(max((value - easy) / float(hard - easy), 0), 1)


def difficulty(foe):
    """狙击枪这一杀有多难，大约 0 到 110 分。开镜以后甩枪不难，所以要几样合起来看：
    露头 0.2 秒就打中得 40 分，0.6 秒以上不得分；准星追了 30 度得 40 分（人早就看见了的打折）；
    他每秒跑过 60 度得 20 分；人很小很远得 10 分；一秒之内刚被闪过、刚出烟得 20 分。
    开枪时根本看不见他（穿墙、隔着烟）算 100 分。"""
    if not foe.seen:
        return 100.0
    t = foe.seen if foe.blind is None else min(foe.seen, foe.blind)
    return ((grade(t, .6, .2, 40) if t >= .05 else 0) +      # 比 0.05 秒还短，多半是没跟上人
            grade(foe.aimed, 3, 30, 40) * (1 - grade(t, .5, 1.0, .6)) +
            grade(foe.speed, 10, 60, 20) + grade(foe.size, 6, 2, 10) +
            (20 if foe.blind is not None and foe.blind <= 1 else 0))


def single(k, conf):
    """单独这一杀值不值得剪：flick / 1tap / snipe，不值得就是空的"""
    if flick(k, conf["flick_degrees"], conf["small_flick_degrees"]):
        return "flick"
    if conf["one_tap"] and one_tap(k):
        return "1tap"
    return "snipe" if k.foe and difficulty(k.foe) >= conf["snipe_points"] else ""


# ---------------------------------------------------------------- 前后两次击杀
def collateral(a, b):
    """一发子弹打死两个"""
    if not a.move or not b.move or a.gun != b.gun or abs(a.t - b.t) > .15:
        return False
    return a.gun in SNIPERS or a.move.fired > 0 and abs(a.move.shot - b.move.shot) < .02


def transfer(a, b):
    """扫射转移：打死 a 以后没松手，接着打死 b"""
    return bool(a.move and b.move and a.move.fired and b.move.fired and a.gun == b.gun and
                b.move.first <= a.move.shot + .02 < b.move.shot)


# ---------------------------------------------------------------- 残局
def alone(k):
    """打死他的时候，自己这边只剩自己一个了"""
    return bool(k.alive) and k.alive[0] == 1


def clutch(kills, changes, won):
    """这一回合是不是残局：一个人对着两个以上，打死了至少两个，赢没赢都算；只打死一个的，要赢下来才算。
    changes 是每一回合结束的时刻，won 是其中自己赢的。返回一打几，比如 "1v2"，不是残局就是空的。"""
    mine = [k for k in kills if alone(k)]
    if not mine:
        return ""
    against = max(mine[0].alive[1], 1)
    over = [c for c in changes if mine[0].time - 3 < c <= mine[-1].time + 45]          # 包炸要等 45 秒
    return "1v%d" % against if over and over[0] in won or against > 1 and len(mine) > 1 else ""


def linked(a, b, timing):
    """残局里前后两杀中间不剪的：隔得不太久，或者再久一点，可是从前一杀起就只剩自己，一直守在同一个地方等人"""
    gap = b.time - a.time
    return alone(b) and (gap <= timing["clutch_join"] or alone(a) and gap <= timing["clutch_stay"] and (b.stayed or 0) >= STAYED)


def uses(held, kills, stops, timing):
    """同一个大招收起来一会儿又拿出来的，算同一次；不过前一次拿出来以后，要不太久就有击杀，不然全是跑路。
    拿出来很久才打死第一个的也一样，从第一杀算起。stops 是死了或者回合结束的时刻，隔着它的不算"""
    out, first = [], kills[0].time
    for name, x, y in sorted(held, reverse=True):             # 同一个大招的排在一起，从后往前
        x = first if x + timing["join"] < first < y + 1 else x
        wait = timing["join" if x < first else "clutch_join"]                # 打死第一个以前，等不了那么久
        soon = any(x - 1 < k.time <= x + wait for k in kills)
        if out and out[-1][0] == name and out[-1][1] - y <= timing["join"] and soon and \
                not any(y - 1 < t < out[-1][1] for t in stops):
            out[-1][1] = x
        else:
            out.append([name, x, y])
    return out


def whole(s, held, timing, rounds={}, deaths=(), won=()):
    """这一处里从头到尾不能剪断的几段 [(从, 到)]，剪的时候头尾还会各多留一秒，不过不进下一回合：
    残局里两杀隔得不太久的，最后一杀过后不太久就分出输赢的；用大招打死的，整个大招都留着，只有一杀的除外。
    held 见 ability.stretches，timing 见 cutter.TIMING，rounds、deaths、won 见 cutter.segments。"""
    out, seconds, last, stay = [], timing["clutch_join"], s.kills[-1].time, timing["died"] - 1
    if not s.short:
        out += [(a.time, b.time) for a, b in zip(s.kills, s.kills[1:]) if linked(a, b, timing)]
    if not s.short and alone(s.kills[-1]):                    # 自己也死了、分出输赢了，先到哪个算哪个；打死他以前就有了的，不等
        over, until = decided(last, rounds, seconds)
        dead = died(last, over, deaths, won)
        t, y = (over, until) if dead is None else (dead, dead + stay)
        out += [(last, y)] if last < t <= last + seconds else []
    for name, x, y in uses(held, s.kills, [*rounds, *deaths], timing) if len(s.kills) > 1 else ():
        if any(k.gun == name and x - 1 < k.time < y + 1 for k in s.kills):               # 拿着它死的，留到死后几秒
            out.append((x, min([d + stay for d in deaths if x < d < y + 2] or [y])))
    return out


def special(kills, conf):
    """这一回合不只是凑够了数：有连续击杀、扫射转移、一枪双杀，以少打多，小狙或手枪爆头，
    或者有一杀单独也值得剪"""
    t = [k.time for k in kills]
    return (any(b - a <= seconds for n, seconds in QUICK for a, b in zip(t, t[n - 1:])) or
            any(transfer(a, b) or collateral(a, b) for a, b in zip(kills, kills[1:])) or
            any(outnumbered(k) or small_gun(k) or single(k, conf) for k in kills))


# ---------------------------------------------------------------- 一个录像
def few(kills, conf):
    """单独的几下：一枪双杀、扫射转移，剩下的一杀一杀看"""
    found = []
    for a, b in zip(kills, kills[1:]):
        kind = "collateral" if collateral(a, b) else "transfer" if transfer(a, b) else ""
        if kind and found and found[-1].kills[-1] is a:
            found[-1].kills.append(b)                       # 一口气打死了三个的，是一处
        elif kind:
            found.append(Scene(kind, [a, b], True))
    used = [k for s in found for k in s.kills]
    return found + [Scene(single(k, conf), [k], True) for k in kills if k not in used and single(k, conf)]


def apiece(out, changes):
    """out: [(一个回合的击杀, 里面要剪的几处)]。一个回合一组；中间没看到一回合结束的，放在一起"""
    clips = []
    for i, (g, found) in enumerate(out):
        if i and not apart(out[i - 1][0][-1], g[0], changes):
            clips[-1] += found
        else:
            clips.append(found)
    return clips


def scenes(name, named, kills, changes, conf, won=(), damaged=()):
    """返回 [[Scene]]：一个回合一组，放进同一个成品，都按时间排好。
    changes 是每一回合结束的时刻，won 是其中自己赢的，没有回合的模式是 None；
    damaged 是画面坏掉的几段，击杀全在里面的剪不了，不算。"""
    kills = [k for k in kills if not k.early]                 # 录像开头就在的，击杀本身没录到
    groups = split_rounds(kills, changes)

    def there(found):
        """剪得了的，按时间排好"""
        found = [s for s in found if not all(any(x < k.time < y for x, y in damaged) for k in s.kills)]
        return sorted(found, key=lambda s: s.kills[0].time)
    if won is None and not (named and hints(name)):
        hard = there(few(kills, conf))
        if hard or not named:
            return [hard if conf["leftovers"] else hard[-1:]] if hard else []
    if named:
        return apiece([(g, [Scene("%dk" % count(g), g, len(g) == 1)]) for g in choose(groups, hints(name))], changes)
    out = []                                                  # 有可剪的回合：(击杀, 要剪的几处, 是不是再靠前也要留)
    for g in groups:
        duel = clutch(g, changes, won)
        if count(g) > MANY or count(g) == MANY and (conf["plain_3k"] or duel or special(g, conf)):
            found = [Scene("%dk" % count(g), g, False)]
        elif duel:
            found = [Scene(duel, g, len(g) == 1)]
        else:
            found = few(g, conf)
        if there(found):
            out.append((g, there(found), count(g) >= MANY or bool(duel)))
    out = [(g, found) for i, (g, found, big) in enumerate(out)
           if conf["leftovers"] or big or not any(apart(g[-1], later[0], changes) for later, _, _ in out[i + 1:])]
    return [there(c) for c in apiece(out, changes)]


def label(found):
    """给成品起名用：4k + flick + 1tap，同样的只写一次"""
    seen = []
    for s in sorted(found, key=lambda s: (s.short, -count(s.kills), s.kind)):
        if s.kind not in seen:
            seen.append(s.kind)
    return " + ".join(seen)
