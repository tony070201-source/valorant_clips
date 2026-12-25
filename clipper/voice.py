# -*- coding: utf-8 -*-
"""听声音：什么时候有多响，打死人以后是不是有人正在说话。

中间剪掉的，两头要落在静下来的时候（见 cutter.calm），所以整个录像每 0.1 秒有多响都记下来。

只有一杀的成品很短，停下来的时候队友正说到一半的，等他说完
（最多等几秒见 cutter.TIMING 的 "talk"）。

人说话有音高，每秒振动 80 到 400 下，一句话中间只停一小下。游戏里有的声音也像这样，分不出来也不要紧，
最多就是多留两秒。只读声音，不解画面，所以很快。
"""
import numpy as np

from .ffmpeg import run

RATE, STEP, WIDE = 16000, 400, 800          # 每 1/40 秒看一次，每次看 1/20 秒
PAUSE = .3                                  # 停了这么久，才算说完一句
BEFORE, AFTER = 3.0, 9.0                    # 每次击杀前后各听几秒
TAIL = .2                                   # 最后一个字后面留一点
CELL, DEEP = 4, 250                         # 每几格合起来算一次有多响（0.1 秒）；比这低的嗡嗡声不算
FAINT = .01                                 # 录像里最响的都没这么响，就是没声音。真的录像最响的时候都在它的一百倍以上


def loudness(path):
    """整个录像每 0.1 秒有多响：比它自己响的时候高几分贝，静下来的时候是负二三十。没有声音的录像是空的"""
    sound = np.frombuffer(run(["-v", "error", "-copyts", "-vn", "-i", path, "-map", "0:a:0?", "-ac", "1", "-af",
                               "aresample=%d:async=1:first_pts=0" % RATE, "-f", "s16le", "-"], binary=True)[1], "<i2")
    power, minute = [np.zeros(0)], 60 * RATE
    for i in range(0, len(sound), minute):                  # 一分钟一分钟地算，很长的录像才不会占太多内存
        f = sound[i:i + minute]
        f = f[:len(f) // (CELL * STEP) * CELL * STEP].reshape(-1, STEP).astype(np.float32) / 32768 * np.hanning(STEP)
        heard = np.abs(np.fft.rfft(f, 2 * STEP)) ** 2
        power.append(heard[:, np.fft.rfftfreq(2 * STEP, 1 / RATE) >= DEEP].sum(1).reshape(-1, CELL).mean(1))
    power = np.concatenate(power) + 1e-6
    return [int(round(x)) for x in 10 * np.log10(power / max(np.percentile(power, 95), FAINT))] if len(power) else []


def voiced(sound):
    """每 1/40 秒是不是有人声：够响，而且有音高"""
    w = np.hanning(WIDE).astype(np.float32)
    f = np.lib.stride_tricks.sliding_window_view(sound.astype(np.float32) / 32768, WIDE)[::STEP]
    power = np.abs(np.fft.rfft((f - f.mean(1, keepdims=True)) * w, 2 * WIDE)) ** 2
    hz = np.fft.rfftfreq(2 * WIDE, 1 / RATE)
    level = 10 * np.log10(power[:, (hz > 200) & (hz < 3500)].sum(1) + 1e-9)
    same = np.fft.irfft(power * ((hz > 80) & (hz < 1500)))[:, :WIDE]             # 和自己错开一点以后还有多像
    own = np.correlate(w, w, "full")[WIDE - 1:]
    same = same / (same[:, :1] + 1e-9) / np.maximum(own / own[0], .3)
    pitch = same[:, RATE // 400:RATE // 80].max(1)
    return (level > max(np.percentile(level, 95) - 25, -32)) & (pitch > .62)


def stretches(on, start):
    """连着说话的几段 [[从, 到]]，中间停得很短的连起来。start 是第一格的时间"""
    out = []
    for i in np.where(on)[0]:
        t = start + (i * STEP + WIDE / 2) / RATE
        if out and t - out[-1][1] <= PAUSE:
            out[-1][1] = t
        else:
            out.append([t, t])
    return [[a, b + TAIL] for a, b in out]


def talking(path, kills):
    """每次击杀以后，有人在说话的几段 [[从, 到]]。没有声音的录像是空的"""
    out = []
    for k in kills:
        a = max(k - BEFORE, 0)
        sound = np.frombuffer(run(["-v", "error", "-seek_timestamp", "1", "-ss", "%.3f" % a, "-t", "%.3f" % (k + AFTER - a), "-vn", "-i", path,
                                   "-map", "0:a:0?", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], binary=True, timeout=120)[1], "<i2")
        if len(sound) > RATE:
            out += [[round(float(x), 2), round(float(y), 2)] for x, y in stretches(voiced(sound), a) if y > k and x < k + AFTER - 1]
    return out
