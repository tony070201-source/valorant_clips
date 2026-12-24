# -*- coding: utf-8 -*-
"""打死人以后，是不是有人正在说话。只有一杀的成品很短，停下来的时候队友正说到一半的，等他说完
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
        sound = np.frombuffer(run(["-v", "error", "-ss", "%.3f" % a, "-t", "%.3f" % (k + AFTER - a), "-vn", "-i", path,
                                   "-map", "0:a:0?", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], binary=True, timeout=120)[1], "<i2")
        if len(sound) > RATE:
            out += [[round(float(x), 2), round(float(y), 2)] for x, y in stretches(voiced(sound), a) if y > k and x < k + AFTER - 1]
    return out
