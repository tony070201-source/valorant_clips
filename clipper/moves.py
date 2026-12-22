# -*- coding: utf-8 -*-
"""看一次击杀是怎么打出来的：致命的是哪一枪、连着开了几枪、开枪前镜头甩了多少度。

用扫描时存下来的击杀前后约两秒、每秒 60 张的小图。
子弹数靠认数字。镜头转动不用认出人在哪儿，只比较相邻两张图：先把画面按视角展开（Valorant 的
横向视角固定是 103 度），镜头一转，展开后的画面就是整个平移，量平移了多少就知道转了几度。
"""
from collections import namedtuple

import numpy as np

from . import killfeed, reader
from .shapes import SHAPES, unit

FOV = 103.0          # 16:9 时的横向视角
LAG = .12            # 从开枪到右上角出现提示，一般隔这么久
BURST = .45          # 两枪隔不到这么久，算连着开的

# shot 是致命那一枪的时间；fired 是连着开到这一枪用了几发，看不出来是 0；
# degrees 和 seconds 是开枪前那一下甩了多少度、用了多久，speed 是最快时每秒几度
Move = namedtuple("Move", "shot fired degrees seconds speed")


# ---------------------------------------------------------------- 镜头转了多少
class Lens(object):
    """把画面展开成角度。只取中间偏上的一块：避开小地图、击杀提示和手里的枪，它们不跟着转。"""
    STEP = .25                                              # 一格几度

    def __init__(self, w=480, h=270, yaw=(-33, 28), pitch=(-24.5, 3)):
        f = h * 8 / 9 / np.tan(np.radians(FOV / 2))         # 按高度算，16:10 的屏幕也对
        a, b = np.meshgrid(np.radians(np.arange(*yaw, self.STEP)), np.radians(np.arange(*pitch, self.STEP)))
        x, y = w / 2 + f * np.tan(a), h / 2 + f * np.tan(b) / np.cos(a)
        self.x, self.y = np.clip(x.astype(int), 0, w - 2), np.clip(y.astype(int), 0, h - 2)
        self.fx, self.fy = (x - self.x).astype(np.float32), (y - self.y).astype(np.float32)
        self.window = np.outer(np.hanning(a.shape[0] + 2)[1:-1],
                               np.hanning(a.shape[1] + 2)[1:-1]).astype(np.float32)

    def see(self, img):
        """只留轮廓：开枪的火光、闪光弹改变亮度，但不改变轮廓的位置"""
        g = img.astype(np.float32).mean(-1)
        x, y, fx, fy = self.x, self.y, self.fx, self.fy
        v = ((g[y, x] * (1 - fx) + g[y, x + 1] * fx) * (1 - fy) +
             (g[y + 1, x] * (1 - fx) + g[y + 1, x + 1] * fx) * fy)
        dx, dy = np.zeros_like(v), np.zeros_like(v)
        dx[:, 1:-1], dy[1:-1] = v[:, 2:] - v[:, :-2], v[2:] - v[:-2]
        e = np.minimum(np.hypot(dx, dy), 40)
        return np.fft.rfft2((e - e.mean()) * self.window)

    def turn(self, a, b):
        """从画面 a 到画面 b 转了多少度：(向右, 向下)"""
        c = a * np.conj(b)
        r = np.fft.irfft2(c / (np.abs(c) + 1e-3 * np.abs(c).max() + 1e-9), self.window.shape)
        h, w = r.shape
        y, x = divmod(int(r.argmax()), w)

        def fine(p, q, s):                                  # 峰值在格子之间，用旁边两格修正
            k = p - 2 * q + s
            return 0.0 if abs(k) < 1e-12 else float(np.clip(.5 * (p - s) / k, -.5, .5))
        dx = x + fine(r[y, x - 1], r[y, x], r[y, (x + 1) % w])
        dy = y + fine(r[y - 1, x], r[y, x], r[(y + 1) % h, x])
        return (dx - w * (dx > w / 2)) * self.STEP, (dy - h * (dy > h / 2)) * self.STEP


def turns(pictures):
    """相邻两张图之间转了多少度，比图少一个"""
    lens = Lens(pictures[0].shape[1], pictures[0].shape[0])
    seen = [lens.see(p) for p in pictures]
    return np.array([lens.turn(a, b) for a, b in zip(seen, seen[1:])])


# ---------------------------------------------------------------- 开了几枪
def _digits():
    out = []
    for name, a in SHAPES["digit"]:
        c = np.where(a.max(0) > .3)[0]
        a = a[:, c[0] - 1:c[-1] + 2]
        out.append((int(name), a.shape, unit(a.ravel()), a.shape[1] - 2))
    return out


DIGITS = _digits()


def _digit(f, first, last):
    """右边在第 first 到 last 格的数字：(多像, 几, 右边在第几格)"""
    best = (0.0, 0, 0)
    for n, (h, w), u, edge in DIGITS:
        win = np.lib.stride_tricks.sliding_window_view(f[4:h + 8, first - edge:last - edge + w], (h, w))
        cols = win.shape[1]
        win = win.reshape(-1, h * w)
        win = win - win.mean(1, keepdims=True)
        s = win @ u / (np.linalg.norm(win, axis=1) + .3)
        i = int(s.argmax())
        if s[i] > best[0]:
            best = float(s[i]), n, first + i % cols
    return best


def bullets(ammo):
    """子弹数（160 x 60 的小图）。拿着刀、放技能时没有，返回 None"""
    a = ammo.min(-1).astype(np.float32)
    a = np.clip(((a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2]) / 4 - 90) / 140, 0, 1)
    s, ones, x = _digit(a, 37, 44)                           # 1 比别的数字窄，右边靠里一些
    if s < .68:
        return None
    s, tens, _ = _digit(a, x - 17, x - 8)
    return tens * 10 + ones if s > .69 else ones


def shots(times, numbers):
    """子弹数每少一发就是开了一枪。返回每一枪的时间。"""
    out, last, seen = [], None, 0.0
    for i, t in enumerate(times):
        near = [n for n in numbers[max(0, i - 2):i + 3] if n is not None]
        n = max(set(near), key=near.count) if near else None
        if n is None or near.count(n) < 3:                   # 前后五张里有三张一样才算数
            continue
        if last is not None and 0 < last - n <= 6:
            k = last - n
            out += [t] if k == 1 else [seen + (t - seen) * (j + 1) / k for j in range(k)]
        last, seen = n, t
    return [float(t) for t in out]


# ---------------------------------------------------------------- 合起来
def moment(times, feeds, kill):
    """这次击杀的提示出现的那一帧是第几张。没找到返回 None"""
    idx = [i for i, t in enumerate(times) if kill.before - .06 <= t <= kill.t + .3]
    rows = [killfeed.find_rows(feeds[i]) for i in idx]
    left, border = kill.place
    first = None
    for i, now in zip(reversed(idx), reversed(rows)):
        if any(abs(r.left - left) <= 3 and abs(r.border - border) <= 4 for r in now):
            first = i
        elif first is not None and first - i > 3:
            break
    return first


def deadly(shot_times, notice):
    """哪一枪打死的：(时间, 连着开到这一枪用了几发)"""
    before = [t for t in shot_times if t <= notice - .02]
    if not before:
        return None
    i = int(np.argmin([abs(notice - LAG - t) for t in before]))
    if notice - before[i] > BURST:
        return None
    k = i
    while k and before[k] - before[k - 1] < BURST:
        k -= 1
    return before[i], i - k + 1


def swing(times, turned, shot):
    """开枪前那一下甩了多少度：(度, 秒, 最快每秒几度)。turned[i] 是 times[i] 相对前一张转了多少。

    看开枪前三分之一秒里，准星从哪儿开始、转到开枪时的方向，最多差多少度。甩到以后停一小下、
    稍微修正再开枪，也算在内。开枪那一帧不算：后坐力会让镜头往上跳。"""
    idx = [i for i in range(len(times)) if shot - .35 < times[i] < shot - .006]
    if len(idx) < 3:
        return 0.0, 0.0, 0.0
    d = turned[idx]
    left = np.cumsum(d[::-1], 0)[::-1]                       # 从这一刻到开枪，一共转了多少
    far = np.hypot(left[:, 0], left[:, 1])
    a = int(far.argmax())
    if far[a] < .5:
        return 0.0, 0.0, 0.0
    a = max(i for i in range(a, len(far)) if far[i] > .9 * far[a])       # 真正开始甩的那一刻
    b = next(i for i in range(a, len(far)) if i + 1 == len(far) or far[i + 1] < .15 * far[a])
    fast = np.hypot(*(np.cumsum(np.vstack([[0, 0], d]), 0)[3:] - np.cumsum(np.vstack([[0, 0], d]), 0)[:-3]).T)
    return float(far[a]), (b - a + 1) / 60.0, float(fast.max() * 20)    # 速度按连着三帧算，不怕单帧量错


def study(times, frames, kill):
    """frames 是一小段每秒 60 张的拼图（reader.KILL）。返回 Move，看不清返回 None"""
    def part(i, name):
        return reader.part(frames[i], reader.KILL, name)
    i = moment(times, [part(j, "feed") for j in range(len(times))], kill)
    if i is None:
        return None
    fired = shots(times, [bullets(part(j, "ammo")) for j in range(len(times))])
    shot, n = deadly(fired, times[i]) or (times[i] - LAG, 0)
    a = max(0, i - 60)
    turned = turns([part(j, "full") for j in range(a, i + 1)])
    best = swing(times[a + 1:i + 1], turned, shot)
    if n > 1:                                               # 连着开的，也看第一枪之前
        first = [t for t in fired if t <= shot][-n]
        if shot - first < .6:
            best = max(best, swing(times[a + 1:i + 1], turned, first))
    return Move(float(shot), n, *best)
