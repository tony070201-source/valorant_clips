# -*- coding: utf-8 -*-
"""接口处等不到安静的（见 cutter.calm），声音先弱下去再起来；整个成品停的时候还很响的，也弱下去。都不会突然掐断。

成品是原样拼起来的，没有重新编码，这里也不是整条声音重来，只换接口前后加起来半秒多的那一点。
录像里的声音是 AAC，一小包一小包的，一包大约 1/47 秒：把接口那三十来包解开，调小，重新编码，写回原来的位置。
新的一包比原来的短，用 AAC 自己的填充补到一样长，所以文件里别的什么都不用动：
画面、其余的声音、每一包的时间，都和原片一模一样。
"""
import mmap

import numpy as np

from . import reader
from .ffmpeg import run

BACK = .625                     # 起来比弱下去快：弱下去用 0.4 秒的话，起来用 0.25 秒
FAINT = .01                     # 最轻的时候留下百分之一，听不见了。真的弄成没有，编码器会把省下来的都堆到后面一包，就放不下了
KBPS = 160, 128, 96, 64, 48, 32     # 用多少码率重新编码，从高的试起：新的一包不能比原来的大
BLOCK = 1024                    # 一包里，每个声道有几个采样
EDGE = 3                        # 前后多解、多编几包：一包和前一包叠在一起才是完整的声音，编码器开头也要适应一下
SHORT = 16                      # 比这短的一包（字节）不换：画面的数据里可能碰巧也有一样的，会写错地方。差不多没声音的才这么短
CLOSE = .5                      # 写好以后再解开听，和想要的差得比这多，就放回原样
RATES = 96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350


def split(adts):
    """一长串拆成一包一包的。每包前面有 7 个字节的说明，里面写着这一包有多长"""
    out, i = [], 0
    while i + 7 <= len(adts):
        long = max((adts[i + 3] & 3) << 11 | adts[i + 4] << 3 | adts[i + 5] >> 5, 7)
        out.append(adts[i:i + long])
        i += long
    return out


def packets(clip, track):
    """成品里第几条声音的每一小包。没有这一条的、不是 AAC 的，一包都没有"""
    return split(run(["-v", "error", "-i", clip, "-map", "0:a:%d" % track, "-c", "copy", "-f", "adts", "-"], binary=True)[1])


def decode(some, channels):
    out = run(["-v", "error", "-f", "aac", "-i", "-", "-f", "f32le", "-"], binary=True, data=b"".join(some))[1]
    return np.frombuffer(out, "<f4").reshape(-1, channels)


def encode(sound, rate, kbps):
    """编码器最前面会多出一包，不要"""
    return split(run(["-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", str(sound.shape[1]), "-i", "-",
                      "-c:a", "aac", "-b:a", "%dk" % kbps, "-f", "adts", "-"], binary=True, data=sound.astype("<f4").tobytes())[1])[1:]


def differ(a, b):
    """两段声音差多少，0 是一样。只比低的那些：高的沙沙声，编码器只记个大概"""
    a, b = (x[:len(x) // 8 * 8].reshape(-1, 8, x.shape[1]).mean(1) for x in (a, b))
    return np.sqrt(np.square(a - b).mean() / (np.square(b).mean() + 1e-12))


def fill(packet, size):
    """把一包补到 size 个字节。补的是 AAC 的填充，编码器凑码率的时候放的就是它，播放器都会跳过去。

    一包的最后是 111，再用 0 凑满一个字节。填充要放在 111 前面：110，四位长度，然后是那么多个字节。
    长度写 15 的，后面还有八位，再加上那么多、减掉一。"""
    bits = format(int.from_bytes(packet, "big"), "0%db" % (8 * len(packet))).rstrip("0")[:-3]
    while 8 * size - len(bits) >= 10:
        n, more = (8 * size - len(bits) - 10) // 8, ""
        if n >= 15:
            n = min(n - 1, 269)
            more = format(n - 14, "08b")
        bits += "110" + (("1111" + more) if more else format(n, "04b")) + "0" * 8 * n
    return int((bits + "111").ljust(8 * size, "0"), 2).to_bytes(size, "big")


def quieter(sound, when, at, down):
    """一条声音：sound 是每一小包，when 是每一包从第几秒开始。第 at 秒是接口，前面 down 秒弱下去，后面再起来；
    at 在最后的是结尾，弱下去就完了。
    返回 (换掉的从第几包起, 换成哪几包, 到第几包为止要解开来核对, 应该听到的)，做不到的是 None"""
    rate, channels = RATES[min(sound[0][2] >> 2 & 15, 12)], (sound[0][2] & 1) << 2 | sound[0][3] >> 6
    step = BLOCK / rate
    join = int(np.searchsorted(np.add(when, step / 2), at))              # 接口后面的第一包，见 cutter.only_inside
    a, b = join - int(np.ceil(down / step)) - 1, join + int(np.ceil(BACK * down / step)) + 2
    ending = b > len(sound)
    if ending:                                               # 最后几包常常差不多是空的，不用换
        b = max((i + 1 for i, x in enumerate(sound) if len(x) - 7 >= SHORT), default=0)
    first, last = a - 2 * EDGE, min(b + EDGE, len(sound))
    if len(when) != len(sound) or first < 0 or not 0 < channels < 7:      # 写着 7 的是八个声道，写着 0 的不知道几个
        return None
    if min((len(x) - 7 for x in sound[a:b]), default=0) < SHORT:
        return None
    heard = decode(sound[first:last], channels)
    if len(heard) != (last - first) * BLOCK:
        return None
    t = (np.arange(len(heard)) / BLOCK + first - join) * step             # 每个采样离接口几秒
    want = np.maximum(np.interp(t, [-down, 0, step, step + BACK * down], [1, 0, 0, not ending]), FAINT)[:, None] * heard
    want = want[EDGE * BLOCK:]
    more = np.zeros((EDGE * BLOCK, channels), want.dtype)                 # 结尾后面没有了，垫一点没声音的，编码器才放得出最后几包
    for kbps in KBPS:
        new = [x[7:] for x in encode(np.concatenate([want, more]), rate, kbps)[EDGE:EDGE + b - a]]
        if len(new) == b - a and all(len(x) <= len(y) - 7 for x, y in zip(new, sound[a:b])):
            return a, [fill(x, len(y) - 7) for x, y in zip(new, sound[a:b])], last, want
    return None


def write(clip, sound, first, new):
    """把第 first 包起的几包换成 new，一样长。成品里一条声音的每一包是按先后放的，从头一包一包找过去"""
    with open(clip, "r+b") as f, mmap.mmap(f.fileno(), 0) as whole:
        places, at = [], 0
        for x in sound[:first + len(new)]:
            at = whole.find(x[7:], at)
            if at < 0:
                return False
            places.append(at)
            at += len(x) - 7
        for at, x in zip(places[first:], new):
            whole[at:at + len(x)] = x
    return True


def soften(clip, at, down):
    """成品第 at 秒是个接口，或者就是结尾：声音在前面 down 秒里弱下去，后面再起来。有几条声音就都做。
    返回做成了没有。没做成的那一条，一个字节都不变。接口旁边本来就没声音的那一条（比如单独录的、静音的麦克风）不用做"""
    track, done, at = 0, True, at + reader.begins(clip)
    while True:
        sound = packets(clip, track)
        if not sound:
            return done and track > 0
        when = [t for _, _, t, _ in reader.packets(clip, [], which="a:%d" % track)]
        if all(len(x) - 7 < SHORT for x, t in zip(sound, when) if abs(t - at) < down):
            track += 1
            continue
        made = quieter(sound, when, at, down)
        good = bool(made) and write(clip, sound, *made[:2])
        if good:
            first, new, last, want = made
            again = decode(packets(clip, track)[first - EDGE:last], want.shape[1])
            good = again.shape == want.shape and differ(again[BLOCK:], want[BLOCK:]) < CLOSE
            if not good:
                write(clip, sound[:first] + [b"\0" * 7 + x for x in new], first, [x[7:] for x in sound[first:first + len(new)]])
        done, track = done and good, track + 1
