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

# shot 是致命那一枪的时间；fired 是连着开到这一枪用了几发，看不出来是 0，first 是其中第一发的时间；
# degrees 和 seconds 是开枪前那一下甩了多少度、用了多久，speed 是最快时每秒几度
Move = namedtuple("Move", "shot first fired degrees seconds speed")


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


def steady(numbers):
    """去掉看错的：前后五张里有三张一样才算数，不然当作没看见（None）"""
    out = []
    for i in range(len(numbers)):
        near = [n for n in numbers[max(0, i - 2):i + 3] if n is not None]
        n = max(set(near), key=near.count) if near else None
        out.append(n if near.count(n) >= 3 else None)
    return out


def shots(times, numbers):
    """子弹数每少一发就是开了一枪。返回每一枪是在哪两张图之间开的：[(还没少的时间, 已经少了的时间)]"""
    out, last, seen = [], None, 0.0
    for t, n in zip(times, steady(numbers)):
        if n is None:
            continue
        if last is not None:
            if n < 10 <= last:                               # 十位被枪身上的花纹挡住了，只看见个位
                n = last - (last - n) % 10
            k = last - n
            if 0 < k <= 6:
                out += [(seen + (t - seen) * j / k, seen + (t - seen) * (j + 1) / k) for j in range(k)]
        last, seen = n, t
    return out


def spare(ammo):
    """子弹数右边小一圈的备弹数（同一张 160 x 60 的小图）。不用认是几，只要看得出变没变，所以只留白的"""
    return np.clip((ammo[22:39, 114:136].min(-1).astype(np.float32) - 150) / 80, 0, 1)


def same_gun(before, after):
    """备弹数还是不是同一个：开枪不会变，换枪、换弹才会变。before、after 是前后几张图的 spare，离得近的在前面。
    后面的景物太亮，看着也是白的，可是它会动，几张图里一直都白的才是数字。两位分开比，有一位不像就不是"""
    def like(a, b):
        a, b = a - a.mean(), b - b.mean()
        return (2 * (a * b).sum() + 4) / ((a * a).sum() + (b * b).sum() + 4)

    def always(near):                                        # 几把枪换来换去的，会把数字全抹掉，那样的不能比
        return [a for i, a in enumerate(np.minimum.accumulate(near)) if not i or a.sum() > 12]
    return max(min(like(a[:, :11], b[:, :11]), like(a[:, 10:], b[:, 10:])) for a in always(before) for b in always(after)) > .85


def counted(times, numbers, spares):
    """看得到子弹数的那几张图：[(时间, 几发, 备弹)]。前后都一样、只有这一张不同的，是看错了，不要"""
    seen = [(float(t), n, s) for t, n, s in zip(times, numbers, spares) if n is not None]
    return [x for i, x in enumerate(seen) if not (0 < i < len(seen) - 1 and seen[i - 1][1] == seen[i + 1][1] != x[1])]


def changed(seen, i):
    """第 i 张是不是换了枪、换了弹：前后各看四张"""
    return not same_gun([s for _, _, s in seen[max(i - 4, 0):i][::-1]], [s for _, _, s in seen[i:i + 4]])


def reloads(times, numbers, spares):
    """换弹的几段 [[从, 到]]：子弹多了，备弹数也变了。弹匣装上去的那一刻数字才变，那以前手上已经忙了一两秒，
    以后还有一小会儿。换了一把子弹更多的枪，也会当成换弹；把枪掏出来也要这么久，一样不该剪在里面"""
    seen = counted(times, numbers, spares)
    return [[round(b[0] - 1.75, 2), round(b[0] + .5, 2)] for i, (a, b) in enumerate(zip(seen, seen[1:]), 1)
            if b[1] > a[1] and b[0] - a[0] < 1.1 and changed(seen, i)]


def firing(times, numbers, spares):
    """整段录像里自己什么时候在开枪：[[从, 到]]。一秒只有几张图，所以只看前后两张之间子弹数少了没有。
    备弹数也变了的，是换了一把枪。隔了很久才又看到子弹数的，是开完枪马上切了刀，算在刚看不到的那一秒里：
    把枪拿出来要将近一秒，那时候子弹数已经看得到了，不会一拿出来就少"""
    seen = counted(times, numbers, spares)
    out, n = [], None                                        # n 是上一张图里还有几发
    for i, (y, m, _) in enumerate(seen):
        if i and m != n and not changed(seen, i):
            x = seen[i - 1][0]
            if m < 10 <= n:                                  # 十位被枪身上的花纹挡住了，只看见个位
                m = n - (n - m) % 10
            if 0 < n - m <= 17 * min(y - x, 1) + 2:          # 少得比最快的枪还快的，也是换了枪
                if not out or out[-1][1] != x:
                    out.append([x, x])
                out[-1][1] = min(y, x + 1)
        n = m
    return out


def hidden(times, numbers, notice):
    """开完枪马上冲刺、切刀，子弹数还没变就不见了。不见之前一直没变过，说明只开了这一枪。
    返回它不见的时间；不是这种情况返回 None"""
    seen = [(t, n) for t, n in zip(times, steady(numbers)) if n is not None and t <= notice]
    if not seen or not notice - BURST < seen[-1][0] < notice - .03:
        return None
    end, n = seen[-1]
    return float(end) if all(m == n for t, m in seen if t > end - BURST) else None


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


def deadly(fired, notice):
    """fired 里哪一枪打死的：(时间, 连着开到这一枪用了几发, 第一发的时间)。没有合适的返回 None"""
    want, best = notice - LAG, None
    for i, (a, b) in enumerate(fired):
        t = b if b - a < .05 else min(max(want, a), b)       # 中间没看清时，取最说得通的时间
        if notice - BURST <= t <= notice + .035 and (best is None or abs(t - want) < abs(best[0] - want)):
            best = t, i
    if best is None:
        return None
    t, i = best
    k = i
    while k and fired[k][1] - fired[k - 1][1] < BURST:
        k -= 1
    return float(t), i - k + 1, float(t if k == i else fired[k][1])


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
    ammo = [bullets(part(j, "ammo")) for j in range(len(times))]
    once, unknown = hidden(times, ammo, times[i]), times[i] - LAG
    shot, n, first = deadly(shots(times, ammo), times[i]) or (once and (once, 1, once)) or (unknown, 0, unknown)
    a = max(0, i - 66)                                      # 往前看一秒多一点
    turned = turns([part(j, "full") for j in range(a, i + 1)])
    best = swing(times[a + 1:i + 1], turned, shot)
    if .001 < shot - first < .6:                            # 连着开的，也看第一枪之前
        best = max(best, swing(times[a + 1:i + 1], turned, first))
    return Move(float(shot), float(first), n, *best)
