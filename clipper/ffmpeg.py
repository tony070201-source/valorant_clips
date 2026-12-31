# -*- coding: utf-8 -*-
"""运行 ffmpeg。第一次用会自动下载，装在单独的文件夹里，不影响别的软件。"""
import collections
import contextlib
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time

IS_WIN = os.name == "nt"
LIB = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                   "valorant-highlights", "lib")
FLAGS = 0x00004000 | 0x08000000 if IS_WIN else 0   # 低优先级 + 不弹黑窗
_exe = None


def bootstrap():
    """第一次运行时下载 ffmpeg（和 numpy，如果没有）。要在 import numpy 之前调用。"""
    if os.path.isdir(LIB) and LIB not in sys.path:
        sys.path.append(LIB)
    need = []
    try:
        import numpy  # noqa: F401
    except Exception:
        need.append("numpy")
    try:
        import imageio_ffmpeg  # noqa: F401
    except Exception:
        need.append("imageio-ffmpeg")
    if not need:
        return
    print("第一次运行，正在下载需要的组件：%s（约 40-60 MB）……" % "、".join(need), flush=True)
    os.makedirs(LIB, exist_ok=True)
    rc = subprocess.call([sys.executable, "-m", "pip", "install", "--quiet",
                          "--disable-pip-version-check", "--only-binary=:all:", "--upgrade",
                          "--target", LIB] + need)
    if rc:
        print("\n下载失败。请检查网络后重新双击运行。")
        sys.exit(1)
    if LIB not in sys.path:
        sys.path.append(LIB)
    import importlib
    importlib.invalidate_caches()


def exe():
    global _exe
    if _exe is None:
        import imageio_ffmpeg
        _exe = imageio_ffmpeg.get_ffmpeg_exe()
    return _exe


def run(args, binary=False, timeout=1800, data=None):
    """跑完再返回 (返回码, 标准输出, 日志)。data 是从标准输入喂给它的"""
    p = subprocess.run([exe(), "-hide_banner", "-nostdin"] + args, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, creationflags=FLAGS, timeout=timeout, input=data)
    err = p.stderr.decode("utf-8", "replace")
    return p.returncode, (p.stdout if binary else p.stdout.decode("utf-8", "replace")), err


@contextlib.contextmanager
def encoder(size, dst, crf):
    """with encoder(...) as add：add(rgb24 的图) 一张一张存成一个小视频。画面只在本机用来重做识别。
    没存完整（比如磁盘满了）就报错：少了画面，会被当成那里没有击杀。别的错原样传出去。"""
    with tempfile.TemporaryFile() as log:   # 日志不走管道：存的时候没人读，满了以后两边会互相等着
        p = subprocess.Popen(
            [exe(), "-hide_banner", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", "%dx%d" % size, "-r", "4", "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
             "-pix_fmt", "yuv444p", "-crf", str(crf), "-f", "mp4", dst],
            stdin=subprocess.PIPE, stderr=log, creationflags=FLAGS)
        stuck = None
        try:
            yield lambda img: p.stdin.write(img.tobytes())
        except OSError as e:                # 写不进去：多半是它自己先停了，原因在日志里
            stuck = e
        finally:
            try:
                p.stdin.close()
            except OSError:
                pass
            p.wait()
        if p.returncode:
            log.seek(0)
            why = log.read().decode("utf-8", "replace").strip()[-300:]
            raise RuntimeError("小图没存下来：" + (why or "返回码 %d" % p.returncode))
        if stuck:
            raise stuck


def pictures(path, size):
    """自己存的小视频里的所有画面，一张一张给出来"""
    import numpy as np
    w, h = size
    p = subprocess.Popen([exe(), "-hide_banner", "-nostdin", "-v", "error", "-threads", "2", "-i", path,
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=FLAGS)
    try:
        while True:
            buf = p.stdout.read(w * h * 3)
            if len(buf) < w * h * 3:
                return
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def stream(args, size, on_frame, idle=40, total=900):
    """边解边收：每解出一张就调用 on_frame(时间, 图)。
    args 里的滤镜要以 showinfo 结尾并输出 rgb24。返回 (张数, 结束原因, 最后几行日志)。
    超过 idle 秒没有新画面就当作卡住，直接结束这个进程。"""
    import numpy as np
    w, h = size
    need = w * h * 3
    p = subprocess.Popen([exe(), "-hide_banner", "-nostdin", "-nostats"] + args,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=FLAGS)
    times, tail = queue.Queue(), collections.deque(maxlen=40)
    begin = time.monotonic()
    state = dict(beat=begin, why="")

    def read_log():
        for raw in p.stderr:
            line = raw.decode("utf-8", "replace")
            if "Parsed_showinfo" in line:
                m = re.search(r"pts_time:\s*(-?[\d.]+)", line)
                if m:
                    times.put(float(m.group(1)))
            else:
                tail.append(line.strip()[:200])

    def watch():
        while p.poll() is None:
            now = time.monotonic()
            if now - state["beat"] > idle or now - begin > total:
                state["why"] = "卡住"
                p.kill()
                return
            time.sleep(.25)

    log = threading.Thread(target=read_log, daemon=True)
    dog = threading.Thread(target=watch, daemon=True)
    log.start()
    dog.start()
    n = 0
    try:
        while True:
            buf = p.stdout.read(need)
            if len(buf) < need:
                break
            try:
                t = times.get(timeout=20)
            except queue.Empty:
                break
            state["beat"] = time.monotonic()
            on_frame(t, np.frombuffer(buf, np.uint8).reshape(h, w, 3))
            state["beat"] = time.monotonic()
            n += 1
    finally:
        if p.poll() is None and state["why"] == "":
            try:
                p.stdout.close()
                p.wait(5)
            except Exception:
                p.kill()
        p.wait()
        log.join(5)
    return n, state["why"] or ("完成" if p.returncode == 0 else "返回码 %d" % p.returncode), list(tail)
