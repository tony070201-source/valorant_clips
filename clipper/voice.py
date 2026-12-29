# -*- coding: utf-8 -*-
"""听声音：什么时候有多响，什么时候有人在说话。从头到尾听一遍，只读声音，不解画面，所以很快。

中间剪掉的，两头要落在平静的时候（见 cutter.calm）：游戏的声音静下来了，也没有人话说到一半。
成品要停的时候有人正说到一半的，等他说完（最多等几秒见 cutter.TIMING 的 "talk"）。

人声在频谱上是一叠隔得一样远的横线，隔多远就是音高，说话的时候一直在上下动。枪声、脚步是一片沙沙的，没有线；
嗡嗡声、滴答声、技能的声音也有线，可是停在那里不动，或者只有一两条。英雄的台词、播报也是人声，一样算。
"""
import numpy as np

from .ffmpeg import run

RATE, STEP, WIDE = 16000, 400, 1024         # 每 1/40 秒看一次，每次看 1/16 秒
STACKS = (3400, 1.6), (1500, 2.4)           # 到多少 Hz 为止的线，要对得多齐才算人声（分贝）。上面被枪声盖住了，就只看下面的
MOVES = 40                                  # 前后各这么多次里一直不动的线不算
MORE = 60 * STEP                            # 一分钟一分钟听的时候，前后各多听一点（1.5 秒），接起来的地方才听得准
PAUSE, WORD = .5, 6                         # 停得比这久（秒）才算说完一句；一句里有声音的不到这么多次，不是在说话
BREATH, OPENS, LINE = .15, (-.25, 1), 2.5   # 新回合从开始以前 0.25 秒到 1 秒，停过这么久再开口、2.5 秒以前就说完的，是游戏的台词
TAIL = .2                                   # 最后一个字后面留一点
CELL, DEEP = 4, 250                         # 每几格合起来算一次有多响（0.1 秒）；比这低的嗡嗡声不算
FAINT = .01                                 # 录像里最响的都没这么响，就是没声音。真的录像最响的时候都在它的一百倍以上


def listen(path, starts=()):
    """从头到尾听一遍，starts 是每个新回合从第几秒开始。
    返回 (每 0.1 秒有多响, 有人在说话的几段 [[从, 到]])，没有声音的录像两样都是空的。
    有多响，是比录像自己响的时候高几分贝，静下来的时候是负二三十"""
    sound = np.frombuffer(run(["-v", "error", "-copyts", "-vn", "-i", path, "-map", "0:a:0?", "-ac", "1", "-af",
                               "aresample=%d:async=1:first_pts=0" % RATE, "-f", "s16le", "-"], binary=True)[1], "<i2")
    power, voice, minute = [np.zeros(0)], [np.zeros(0, bool)], 60 * RATE
    cuts = list(range(0, len(sound), minute))               # 一分钟一分钟地算，很长的录像才不会占太多内存
    if len(cuts) > 1 and len(sound) - cuts[-1] < minute / 2:
        cuts.pop()                                          # 最后剩下一点点，不知道多响才算响：和前一分钟一起听
    for i, j in zip(cuts, cuts[1:] + [len(sound)]):
        a = max(i - MORE, 0)
        voice.append(voiced(sound[a:j + MORE])[(i - a) // STEP:][:(j - i) // STEP])
        f = sound[i:j]
        f = f[:len(f) // (CELL * STEP) * CELL * STEP].reshape(-1, STEP).astype(np.float32) / 32768 * np.hanning(STEP)
        heard = np.abs(np.fft.rfft(f, 2 * STEP)) ** 2
        power.append(heard[:, np.fft.rfftfreq(2 * STEP, 1 / RATE) >= DEEP].sum(1).reshape(-1, CELL).mean(1))
    power = np.concatenate(power) + 1e-6
    loud = 10 * np.log10(power / max(np.percentile(power, 95), FAINT)) if len(power) else power
    return [int(round(x)) for x in loud], stretches(np.concatenate(voice), starts)


def opening(a, b, start):
    """从 a 说到 b 的，是不是第 start 秒开始的新回合里，游戏自己的那句台词"""
    return OPENS[0] <= a - start <= OPENS[1] and b - start <= LINE


def around(x, n):
    """每一行，和前后各 n 行平均一下；到头的地方有几行算几行"""
    total, i = np.concatenate([np.zeros((1, x.shape[1])), np.cumsum(x, 0, dtype=float)]), np.arange(len(x))
    a, b = np.maximum(i - n, 0), np.minimum(i + n + 1, len(x))
    return (total[b] - total[a]) / (b - a)[:, None]


def voiced(sound):
    """每 1/40 秒是不是有人声：听得见，而且有一叠会动的线"""
    n, hann = len(sound) // STEP, np.hanning(WIDE).astype(np.float32)
    if not n:
        return np.zeros(0, bool)
    padded = np.concatenate([np.zeros(WIDE // 2), sound, np.zeros(WIDE)]).astype(np.float32) / 32768
    f = np.lib.stride_tricks.sliding_window_view(padded, WIDE)[STEP // 2::STEP][:n]
    hz = np.fft.rfftfreq(2 * WIDE, 1 / RATE)
    band, wide = (hz >= 80) & (hz < STACKS[0][0]), hz[1]
    hz, power = hz[band], np.abs(np.fft.rfft(f * hann, 2 * WIDE)[:, band]) ** 2
    lines = 10 * np.log10(power + 1e-7)
    lines = lines - around(lines.T, int(200 / wide)).T                  # 比旁边 200 Hz 亮多少
    lines = np.clip(lines - around(lines, MOVES), -12, 15)
    apart = np.arange(2049) / 4096 / wide                               # 线和线隔 1 / apart 那么多 Hz，80 到 400 的才像人
    like, on = (apart >= 1 / 400) & (apart <= 1 / 80), np.zeros(n, bool)
    for top, enough in STACKS:
        w = lines[:, hz < top]
        w = w * np.hanning(w.shape[1]) ** .5
        neat = (np.fft.rfft(w, 4096)[:, like] * np.exp(-2j * np.pi * apart[like] * hz[0])).real * 2 / w.shape[1]
        on |= around(neat, 1).max(1) > enough
    level = 10 * np.log10(power[:, hz > 200].sum(1) + 1e-9)
    return on & (level > max(np.percentile(level, 95) - 25, -32))


def stretches(on, starts=()):
    """连着说话的几段 [[从, 到]]，单位秒。中间停得很短的是同一句。
    每个新回合一开始，游戏自己几乎都有一句台词，不和前面队友说的连成一句。那时一直说下去的还是队友，照样连着"""
    breath, pause = BREATH * RATE / STEP, PAUSE * RATE / STEP
    words, out, later = [], [], np.inf
    for i in np.flatnonzero(on):
        if words and i - words[-1][1] <= breath:
            words[-1][1:] = i, words[-1][2] + 1
        else:
            words.append([i, i, 1])
    for a, b, n in reversed(words):                                     # 从后往前接，才知道后面这句什么时候说完
        if out and out[-1][0] - b <= pause and not any(opening(out[-1][0] * STEP / RATE, out[-1][1] * STEP / RATE, s) for s in starts):
            out[-1][0], out[-1][2] = a, out[-1][2] + n
        else:
            out.append([a, b, n])
    said = []
    for a, b, n in out:
        if n >= WORD:
            said.append([round(float(a * STEP / RATE), 2), round(float(min((b + 1) * STEP / RATE + TAIL, later)), 2)])
        later = a * STEP / RATE
    return said[::-1]
