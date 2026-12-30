# -*- coding: utf-8 -*-
"""认右上角的击杀提示：整行有一圈黄边、左边是自己头像的，就是自己的击杀。

一条提示在屏幕上停大约 4.75 秒。上面的消失以后它会往上挪，新的总是出现在最下面，偶尔还会被
统计图、闪光挡住。是不是同一条，看它左边和红绿交界的位置、死的是谁（名字和头像），一条只算一次。
从本回合第三杀起，游戏会在头像左边标 III、IV、V……，正好用来核对有没有数错、是不是同一回合。
"""
from collections import namedtuple

import numpy as np

from .score import blur
from .shapes import SHAPES, unit

ROW0, ROW_PITCH, ROW_H, ROWS = 4, 39, 34, 7

# 单张图：宽一点，看着像就先收下（黄线多长、红绿交界两边有多红多绿）
MAYBE = dict(line=.15, red=.25, teal=.30)
# 整条提示取中位数再看。在 1931 条真提示上量过：
OUTLINE = .27        # 上下黄线占多长：自己的都在 .28 以上
EDGE = .2            # 黄框左边那一竖，上下两半都要黄：自己的在 .31 以上，我助攻的（小黄框）在 .08 以下
REACH = .08          # 最右边要有红色：真的在 .14 以上；回看以前的片段时，录像里的录像是 0

LIFE = 5.4           # 看不见一会儿又出现的，离第一次看到不超过这么久才可能是同一条
PAUSE = 5.0          # 最多多久没看见
BAND = 120           # 红绿交界左边看多宽（缩小以后的像素）
OWN = 60, 230        # 自己的名字在黄框左边往右多远的地方：前面是头像，后面是武器

# 一张图里的一行；left 是黄框的左边，border 是红绿交界，mark 是黄框左边标数字的地方，
# band 是交界左边那一截里的白色图案（武器、爆头、穿墙），宽高都缩了一半；me 是自己的名字
Row = namedtuple("Row", "slot line edge reach red teal border left name face mark ult band me")


class Kill(object):
    """自己的一次击杀"""
    __slots__ = ("t", "before", "last", "number", "ult", "early", "gun", "headshot", "wall", "place",
                 "alive", "stayed", "move", "foe")

    def __init__(self, t, before=None, last=None, number=0, ult=False, early=False,
                 gun="", headshot=False, wall=False, place=(-1, -1), alive=None, stayed=None):
        self.t = t               # 第一次看到这条提示的时间
        self.before = t if before is None else before       # 再上一张图的时间，那时还没有它
        self.last = t if last is None else last             # 最后一次看到
        self.number = number     # 游戏标的“本回合第几杀”，从 3 开始；没标是 0
        self.ult = ult           # 对方正开着复活类的大招，游戏不把它算进第几杀
        self.early = early       # 录像（或好画面）一开始它就在了，击杀本身没录到
        self.gun = gun           # 用什么武器，认不出来是空的
        self.headshot = headshot
        self.wall = wall         # 穿墙
        self.place = place       # 这条提示的 (left, border)，用来在别的图里找到它
        self.alive = alive and tuple(alive)      # 打死他之前 (自己这边, 对方) 还活着几个，看不清是 None
        self.stayed = stayed     # 残局里和自己上一杀隔得久的，中间有多少时间（0 到 1）待在同一个地方，见 places。没去看是 None
        self.move = None         # 怎么打的：moves.Move，看不清时是 None
        self.foe = None          # 狙击枪的击杀还有：敌人露头多久、跑多快，enemy.Foe

    @property
    def time(self):
        """击杀发生的时间"""
        return (max(self.before, self.t - 1.0) + self.t) / 2

    def __repr__(self):
        return "Kill(%.2f%s%s)" % (self.time, " 第%d杀" % self.number if self.number else "",
                                   " 大招中" if self.ult else "")


# ---------------------------------------------------------------- 一张图
def masks(img):
    a = img.astype(np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx, mn = a.max(-1), a.min(-1)
    d = np.maximum(mx - mn, 1e-3)
    s = d / np.maximum(mx, 1)
    hue = np.where(mx == r, ((g - b) / d) % 6,
                   np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    yellow = (hue > 47) & (hue < 73) & (s > .33) & (mx > 150)
    teal = (hue > 150) & (hue < 186) & (s > .27) & (mx > 85)
    red = ((hue < 14) | (hue > 335)) & (s > .40) & (mx > 150)      # 紫光照着会偏粉
    return yellow, teal, red


def outline(p):
    """每一列的上下两边是不是都比里面黄"""
    f = p.astype(np.float32)
    yl = np.minimum(f[..., 0], f[..., 1]) - f[..., 2]
    rim = (yl[0:2].mean(0) + yl[32:34].mean(0)) / 2
    inner = (yl[4:7].mean(0) + yl[27:30].mean(0)) / 2
    return rim - inner > 12


def look(p, slot=0):
    """量一行（34 x 720）"""
    y, t, r = masks(p[4:ROW_H - 4])
    yc, tc, rc, n = y.mean(0), t.mean(0), r.mean(0), 34
    ct, cr = np.cumsum(np.r_[0, tc]), np.cumsum(np.r_[0, rc])
    b = np.arange(234, 666)                                 # 左边一段最绿、右边一段最红的地方
    border = int(b[(ct[b] - ct[b - n] + cr[b + n] - cr[b]).argmax()])
    inside = slice(40, max(41, border - 120))
    at = np.where(np.convolve(yc, np.ones(3) / 3, "same")[inside] > .55)[0]      # 黄框左边那一竖
    both = np.minimum(y[:13].mean(0), y[13:].mean(0))       # 上下两半都黄的才算
    edge = np.convolve(both, np.ones(3) / 3, "same")[inside].max()
    left = 39 + int(at[0]) if len(at) else -1
    line = outline(p)[(left if left >= 0 else border - 200) + 56:712].mean() if border > 260 else 0
    low = p.min(-1)                                         # 白字在三个通道里都亮
    name = np.clip((low[5:29, 560:656].astype(np.float32) - 120) / 80, 0, 1).ravel()
    face = p[5:29, 660:716].astype(np.float32).mean(-1).ravel()
    mark = low[14:34, left - 40:left + 4].copy() if left >= 64 else None
    # 对方在复活类大招里被打死时，交界右边有个圆圈图标，顶到上下两边
    near = slice(border - 14, border + 44)
    ult = min((low[:3, near] > 150).mean(), (low[-3:, near] > 150).mean())
    band = np.pad(low[2:32], ((0, 0), (2 * BAND, 0)))[:, border:border + 2 * BAND].astype(np.uint16)
    band = ((band[0::2, 0::2] + band[1::2, 0::2] + band[0::2, 1::2] + band[1::2, 1::2]) >> 2).astype(np.uint8)
    me = np.pad(low[5:29], ((0, 0), (0, OWN[1])))[:, left + OWN[0]:left + OWN[1]] if left >= 0 else None
    return Row(slot, float(line), float(edge), float((r[:, 655:719].mean(0) > .05).mean()),
               float(rc[border:border + 60].mean()), float(tc[border - 60:border].mean()), border, left,
               unit(name), unit(face), mark, float(ult), band, me)


def find_rows(feed):
    """一张图（右上角 720 x 280）里，哪几行像是自己的击杀"""
    out = []
    for k in range(ROWS):
        p = feed[ROW0 + ROW_PITCH * k:ROW0 + ROW_PITCH * k + ROW_H]
        if outline(p[:, 1::2]).sum() < 20:                  # 先看有没有黄线，绝大多数到这里就排除了
            continue
        r = look(p, k)
        if all(getattr(r, name) >= v for name, v in MAYBE.items()):
            out.append(r)
    return out


# ---------------------------------------------------------------- 自己被打死
def find_fall(feed):
    """一张图里有没有自己被打死的那一行：左边红、右边绿，最右边是自己的头像，有黄边。
    没有返回 None。有就返回交界那里多像有个圆圈：大招里倒下、还会站起来的有圆圈，不是真死。"""
    for k in range(ROWS):
        p = feed[ROW0 + ROW_PITCH * k:ROW0 + ROW_PITCH * k + ROW_H]
        if outline(p[:, 1::2]).sum() < 20:
            continue
        y, t, r = masks(p[4:ROW_H - 4])
        if np.minimum(y[:13, 640:].mean(0), y[13:, 640:].mean(0)).max() < .5:       # 右边那一竖：不是 0 就是 1
            continue
        ct, cr = (np.cumsum(np.r_[0, m.mean(0)]) for m in (t, r))
        b, n = np.arange(120, 686), 34                      # 左边一段最红、右边一段最绿的地方
        both = np.minimum(cr[b] - cr[b - n], ct[b + n] - ct[b]) / n
        border = int(b[both.argmax()])
        if both.max() > .4 and outline(p)[border:712].mean() > .4:
            low, near = p.min(-1), slice(border - 30, border + 44)
            return float(min((low[:3, near] > 150).mean(), (low[-3:, near] > 150).mean()))
    return None


def deaths(times, seen):
    """自己什么时候死的。seen 是每个时间的 find_fall。一条提示停不到 5 秒，隔了更久的是另一次；只闪了一下的不算。"""
    found = []
    for t, ring in zip(times, seen):
        if ring is None:
            continue
        if not found or t - found[-1][-1][0] >= PAUSE:
            found.append([])
        found[-1].append((float(t), ring))
    return [f[0][0] for f in found if len(f) > 1 and np.median([ring for _, ring in f]) < .12]


# ---------------------------------------------------------------- 标的是第几杀
NUMERALS = [(int(n), a) for n, a in SHAPES["numeral"]]
_H, _W = NUMERALS[0][1].shape
_UNITS = np.stack([unit(a.ravel()) for _, a in NUMERALS], 1)


def _best_numeral(mark):
    f = np.clip((mark.astype(np.float32) - 150) / 65, 0, 1)
    f = np.pad(f, ((1, 1), (0, 3)), mode="edge")[2:21, 3:47]
    win = np.lib.stride_tricks.sliding_window_view(f, (_H, _W))[:, 3:14]     # 数字右边离黄框约 7 像素
    win = win.reshape(-1, _H * _W)
    win = win - win.mean(1, keepdims=True)
    s = (win @ _UNITS / (np.linalg.norm(win, axis=1, keepdims=True) + .6)).max(0)
    return float(s.max()), NUMERALS[int(s.argmax())][0]


def read_number(marks):
    """marks: 同一条提示在几张图里“黄框左边”那一小块（20 x 44）。返回 3 到 10，没标返回 0。
    有数字的最高分都在 .73 以上，没数字的都在 .62 以下。"""
    if not marks:
        return 0
    votes, top = {}, 0.0
    middle = np.median(np.stack(marks), 0)
    tries = [middle, middle] + marks[::max(1, len(marks) // 6)]
    for m in tries:
        s, n = _best_numeral(m)
        top = max(top, s)
        if s > .6:
            votes[n] = votes.get(n, 0) + 1
    n = max(votes, key=votes.get, default=0)
    return n if n and top >= .67 and votes[n] >= .4 * len(tries) else 0      # 有几张被挡住不要紧


# ---------------------------------------------------------------- 用的什么武器
def _fit(white, shape, nearest, farthest):
    """shape 右边离交界 nearest 到 farthest 格时，最像的地方有多像。返回 (多像, 离交界几格)"""
    h, w = shape.shape
    win = np.lib.stride_tricks.sliding_window_view(np.pad(white, ((1, 1), (0, 0))), (h, w))
    lo, hi = max(0, BAND - farthest - w), BAND - nearest - w + 1
    if hi <= lo:
        return 0.0, 0
    n = hi - lo
    win = win[:, lo:hi].reshape(-1, h * w)
    win = win - win.mean(1, keepdims=True)
    s = win @ unit(shape.ravel()) / (np.linalg.norm(win, axis=1) + .5)
    i = int(s.argmax())
    return float(s[i]), BAND - w - lo - i % n


def read_gun(bands):
    """从同一条提示的几张图里认武器。返回 (武器, 爆头, 穿墙)"""
    white = np.clip((np.median(np.stack(bands), 0) - 150) / 75, 0, 1)
    icons = dict(SHAPES["icon"])
    s = _fit(white, icons["headshot"], 0, 8)[0]              # 有的都在 .43 以上，没有的都在 .40 以下
    headshot = s > .42 and s > _fit(white, dict(SHAPES["gun"])["overdrive"], 0, 8)[0]      # 这个最像它
    wall = _fit(white, icons["wall"], *((17, 26) if headshot else (0, 8)))[0] > .5
    a = 2 + 17 * headshot + 16 * wall                       # 武器在这些图标的左边
    score, gun = max((_fit(white, shape, a, a + 11)[0], name) for name, shape in SHAPES["gun"])
    return gun if score > .6 else "", headshot, wall


# ---------------------------------------------------------------- 一段时间
class Notice(object):
    """屏幕上的一条提示"""

    def __init__(self, t, before, row):
        self.first, self.before, self.rows = t, before, []
        self.add(t, row)

    def add(self, t, row):
        self.last, self.row = t, row
        self.rows.append(row)

    def match(self, t, row):
        """row 有多像这一条；不可能是同一条时返回 0"""
        old, gap = self.row, t - self.last
        if row.slot > old.slot or gap > PAUSE or gap > .7 and t - self.first > LIFE:
            return 0.0
        s = (float(old.name @ row.name) + float(old.face @ row.face)) / 2
        if abs(old.border - row.border) <= 3:
            s += .2
        if old.left >= 0 and row.left >= 0:
            d = abs(old.left - row.left)
            s += .35 if d <= 2 else -.35 if d >= 4 else 0
            if d <= 2 and len(self.rows) == 1 and old.red < .2:      # 刚出现时先是一整条青色
                s += .2
        return s if s >= (.62 if gap <= 1.1 else .75) else 0.0

    def middle(self, name):
        return float(np.median([getattr(r, name) for r in self.rows]))

    def number(self):
        marks = [(r.left, r.mark) for r in self.rows if r.mark is not None]
        if not marks:
            return 0
        mid = int(np.median([x for x, _ in marks]))
        return read_number([m for x, m in marks if abs(x - mid) <= 1] or [m for _, m in marks])


def pair_up(live, t, now):
    """给这张图里的每一行找到它是哪一条：上下顺序不会变，新的只会出现在最下面。
    返回 {第几行: 第几条}"""
    score = [[e.match(t, r) for e in live] for r in now]

    def best(i, j, found):                    # 从最下面一行往上配；found 是下面已经配到过
        if i < 0:
            return 0.0, {}
        total, how = best(i - 1, j, found)
        total -= .6 * found                   # 夹在中间却是新的，说明之前没认出来，少见
        for q in range(j, -1, -1):
            if score[i][q] > 0:
                a, b = best(i - 1, q - 1, True)
                if a + score[i][q] > total:
                    total, how = a + score[i][q], dict(b, **{str(i): q})
        return total, how
    return {int(i): q for i, q in best(len(now) - 1, len(live) - 1, False)[1].items()}


def track(times, rows):
    """按时间顺序跟踪屏幕上的每一条提示，不管是谁的。返回 ([Notice], 最后一张图的时间)"""
    notices, screen, before = [], [], None                   # screen: 还在屏幕上的，按从上到下
    for t, now in zip(times, rows):
        t = float(t)
        screen = [e for e in screen if t - e.last <= PAUSE]
        which = pair_up(screen, t, now)
        found = [screen[which[i]] if i in which else None for i in range(len(now))]
        above = None
        for i, r in enumerate(now):
            e = found[i]
            if e:
                e.add(t, r)
            else:                                            # 新的：排在上面那一行的后面
                e = Notice(t, before, r)
                below = next((x for x in found[i + 1:] if x), None)
                at = screen.index(above) + 1 if above else screen.index(below) if below else len(screen)
                screen.insert(at, e)
                notices.append(e)
            above = e
        before = t
    return notices, before


def follow(times, rows):
    """rows 是每个时间的 find_rows 结果。返回自己的击杀 [Kill]，按时间排好。"""
    notices, end = track(times, rows)
    mine = []
    for e in notices:
        enough = len(e.rows) >= 2 or end - e.first < 1.0     # 只看到一次的，除非录像马上就结束了，不算
        if enough and e.middle("line") >= OUTLINE and e.middle("edge") >= EDGE and e.middle("reach") >= REACH:
            mine.append(e)
    number = {id(e): e.number() for e in mine}

    def ghost(e):
        """同一条又被认了一次：往上滑动的那一瞬间，或者被统计图盖住了一部分"""
        for o in mine:
            if o is e or not o.first - 1 < e.first < o.last + 1:
                continue
            longer = o.last - o.first > e.last - e.first
            if longer and e.last - e.first < 1.0 and end - e.last > .6 and \
                    abs(o.middle("border") - e.middle("border")) <= 3:
                return True
            if o.first < e.first <= o.last and number[id(o)] == number[id(e)] >= 3:
                return True                                  # 同时在屏幕上的两杀，数字不会一样
        return False
    out = []
    for e in mine:
        if ghost(e):
            continue
        left, border = e.middle("left"), e.middle("border")
        clear = [r for r in e.rows if abs(r.border - border) <= 1]
        clear = [r for r in clear if r.slot <= 2] or clear or e.rows      # 第四行往下会被统计图盖住
        out.append(Kill(e.first, e.before, e.last, number[id(e)], e.middle("ult") > .12, e.before is None,
                        *read_gun([r.band for r in clear]), place=(left, border)))
    return out


def own_name(times, rows, kills):
    """自己的名字在提示里的样子：白色的笔画，24 x 170，从 0 到 1。一杀都没有就是空的。
    每一条里都是同一个名字，取中位数，后面的画面和闪光就淡掉了。位置差几格的，叠起来字会糊，没有更准的才用"""
    seen = []
    for k in kills:
        near = [(max(abs(r.left - k.place[0]), abs(r.border - k.place[1])), r.me)
                for t, now in zip(times, rows) if k.t <= t <= k.last for r in now if r.me is not None]
        seen += [me for off, me in near if off <= 1] or [me for off, me in near if off < 5]
    if not seen:
        return np.zeros((0, 0))
    low = np.median(seen, 0).astype(np.float32)
    return np.clip(low - blur(low, 9), 0, 90) / 90
