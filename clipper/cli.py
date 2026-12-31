# -*- coding: utf-8 -*-
"""命令行：python valorant_highlights.py [录像文件夹] [--named | --all | --scan]

分三步：认出每个录像里的击杀（认过的存着，不用再读原片）-> 算好要剪多少、放不放得下 -> 剪。
每一步都是几个进程一起干，显卡和 CPU 一起用。
"""
import csv
import os
import shutil
import signal
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool

from . import files, highlights, scan
from .ffmpeg import IS_WIN
from .highlights import Result

RESERVE_GB = 60                                             # 磁盘至少留这么多空间，低于就停
WORKERS = min(8, max(2, (os.cpu_count() or 4) * 3 // 4))    # 同时处理几个


# ---------------------------------------------------------------- 几个进程一起干
class Failed(str):
    """出错的原因"""


def settle():
    """每个干活的进程开始时：把优先级调低一点，不抢别的软件；按 Ctrl+C 时由主进程来停"""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if IS_WIN:
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)


def attempt(call, *args):
    """出了错只记下原因，不影响别的录像"""
    try:
        return call(*args)
    except Exception as e:
        return Failed((str(e) or repr(e)).replace("\n", " ")[:300])


def together(call, jobs, stop=lambda: False, workers=WORKERS):
    """jobs: [(名字, 参数...)]，按顺序开始。谁先做完先给出谁：(名字, 结果)。stop() 说停就不再开始新的。"""
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # 已经是几个进程一起算了，每个里面不用再分
    os.environ.setdefault("MKL_NUM_THREADS", "1")
    todo, waiting = list(reversed(jobs)), {}
    while todo or waiting:
        with ProcessPoolExecutor(workers, initializer=settle) as pool:
            try:
                while True:
                    while todo and len(waiting) <= workers and not stop():
                        name, *args = todo[-1]
                        waiting[pool.submit(attempt, call, *args)] = name
                        todo.pop()
                    if not waiting:
                        return
                    for f in wait(waiting, return_when=FIRST_COMPLETED).done:
                        yield waiting.pop(f), attempt(f.result)
            except BrokenProcessPool:                       # 有一个进程意外没了：换一批新的，接着做剩下的
                continue


# ---------------------------------------------------------------- 记录
class Report(object):
    """report.csv：每个录像一行，重新跑会更新那一行，不会重复"""
    HEAD = ["片段", "结果", "击杀", "秒", "GB", "说明"]

    def __init__(self, path):
        self.path, self.rows, self.dirty = path, {}, False
        try:
            with open(path, encoding="utf-8-sig", newline="") as f:
                self.rows = {r[0]: r for r in list(csv.reader(f))[1:] if len(r) == len(self.HEAD)}
        except FileNotFoundError:
            pass

    def put(self, name, r):
        if r.state != "已有":
            self.rows[name] = [name, r.state, r.kills, "%.0f" % r.seconds, "%.2f" % r.gb, r.note]
            self.dirty = True

    def write(self, seconds=2):
        """表格软件开着它时写不进去，返回 False，下次再写"""
        def write():
            with open(self.path, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerows([self.HEAD] + [self.rows[k] for k in sorted(self.rows)])
        try:
            if self.dirty:
                files.patiently(write, seconds=seconds)
                self.dirty = False
            return True
        except OSError:
            return False


class Log(object):
    """say("……") 显示一行，同时记到 log.txt 里"""

    def __init__(self, path):
        self.path = path

    def __call__(self, line):
        print(line, flush=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(time.strftime("%m-%d %H:%M:%S ") + line.strip() + "\n")


def left(since, done, rest):
    """大概还要多久，写在一行后面"""
    return "（还剩约 %d 分钟）" % ((time.monotonic() - since) / done * rest / 60 + 1) if done >= 5 and rest else ""


# ---------------------------------------------------------------- 三步
def look_at_all(todo, job, say, keep=False):
    """第一步：认出每个录像里的击杀。返回 {名字: Look 或者 Failed}"""
    out, since = {}, time.monotonic()
    say("第 1 步：认出击杀，%d 个录像" % len(todo))
    for name, r in together(highlights.look, [(scan.stem(p), p, named, job, keep) for p, named in todo]):
        out[name], n = r, len(out) + 1
        bad = isinstance(r, Failed)
        if bad or r.did == "读了一遍原片" or n % 20 == 0 or n == len(todo):
            say("  [%d/%d] %s  %s%s" % (n, len(todo), name, "出错：" + r if bad else r.why or r.did,
                                        left(since, n, len(todo) - n)))
    return out


def cut_all(todo, job, say, looks):
    """第二、三步：算一算有多大，然后剪。返回 (各种结果有几个, 新成品多少 GB)"""
    report = Report(os.path.join(job.check, "report.csv"))
    for name, r in looks.items():
        if isinstance(r, Failed):
            report.put(name, Result("出错", note=r))
        elif r.why:
            report.put(name, Result("没剪", note=r.why))
    todo = [(p, named) for p, named in todo if getattr(looks[scan.stem(p)], "seconds", 0)]
    want = [looks[scan.stem(p)] for p, _ in todo]
    free = shutil.disk_usage(job.work).free / 1e9
    say("第 2 步：要剪 %d 个，一共 %.0f 分钟，大约 %.0f GB。磁盘还剩 %.0f GB" % (
        len(todo), sum(x.seconds for x in want) / 60, sum(x.gb for x in want), free))
    if sum(x.gb for x in want) > free - RESERVE_GB:
        say("  放不下全部。会先剪改过名的，剪到磁盘只剩 %d GB 就停；腾出地方再双击会接着剪" % RESERVE_GB)

    def full():
        return shutil.disk_usage(job.work).free < RESERVE_GB * 1e9
    say("第 3 步：剪")
    count, total, n, since = {}, 0.0, 0, time.monotonic()
    for name, r in together(highlights.do_one, [(scan.stem(p), p, named, job) for p, named in todo], full):
        r = Result("出错", note=r) if isinstance(r, Failed) else r
        report.put(name, r)
        count[r.state], total, n = count.get(r.state, 0) + 1, total + r.gb, n + 1
        what = "%d 杀 %.0f 秒 %.2f GB" % r[1:4] if r.state == "剪好" else r.note
        say("  [%d/%d] %s  %s  %s%s" % (n, len(todo), name, r.state, what, left(since, n, len(todo) - n)))
        if n % 20 == 0:
            report.write()
    if n < len(todo):
        say("磁盘剩余不到 %d GB，先停在这里，还有 %d 个没剪。" % (RESERVE_GB, len(todo) - n))
    if not report.write(30):
        say("report.csv 被别的软件占着，没写进去。关掉那个软件再双击一次就会补上。")
    return "，".join("%s %d 个" % x for x in count.items()) or "没有新的要剪", total


# ---------------------------------------------------------------- 双击时在窗口里问
def number(question, now):
    """问一个数字，直接回车就是用现在的"""
    while True:
        s = input("  %s（直接回车 = %g）：" % (question, now)).strip()
        try:
            return float(s) if s else now
        except ValueError:
            print("  只输入数字就行。")


def ask(named, unnamed, conf):
    """要不要剪没改过名的、里面什么算高光。选了什么会记住，下次一直按回车就行"""
    print("  1 = 只剪改过名的 %d 个" % len(named))
    print("  2 = 全部都剪，再从没改过名的 %d 个里挑高光" % len(unnamed))
    if input("\n输入 1 或 2 再按回车（直接回车 = 2）：").strip() == "1":
        return False
    print("\n没改过名的里面，什么算高光？不想改就一直按回车。")
    new = dict(many_seconds=number("一回合 3 杀以上：要在几秒之内连着打完才算？0 是加起来就算", conf["many_seconds"]),
               flick_degrees=number("甩枪：开枪前准星至少甩多少度？", conf["flick_degrees"]),
               snipe=bool(number("狙击枪一枪一个，要不要也剪？1 是要，0 是不要", int(conf["snipe"]))))
    conf.update(new)
    files.remember(**new)
    return True


def stay_awake():
    """跑的时候别让电脑睡眠，程序结束自动恢复"""
    if IS_WIN:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)


def everything(base, conf, flags, store):
    """从找录像到剪完"""
    named, unnamed, friends = files.collect(base, conf["skip_words"])
    if not named and not unnamed:
        print("在 %s 里没找到 Valorant 录像。" % base)
        return
    only_scan = "--scan" in flags
    both = only_scan or "--all" in flags or ("--named" not in flags and ask(named, unnamed, conf))
    out = os.path.join(base, conf["output"])
    check = os.path.join(out, "_check")
    os.makedirs(base if only_scan else check, exist_ok=True)
    job = highlights.Job(out, check, store, files.workdir(base, base if only_scan else out), conf)
    say = Log(os.path.join(store, "log.txt"))
    todo = [(p, True) for p in named] + [(p, False) for p in unnamed if both]
    if not only_scan:                                        # 有成品的不重剪
        todo = [x for x in todo if not highlights.finished(scan.stem(x[0]), out)]
    since = time.monotonic()
    say("\n开始，共 %d 个。窗口最小化就行；想停就直接关掉，下次双击会接着做。" % len(todo))
    try:
        looks = look_at_all(todo, job, say, only_scan)
        if only_scan:
            done, total = "出错 %d 个" % sum(isinstance(r, Failed) for r in looks.values()), 0.0
        else:
            done, total = cut_all(todo, job, say, looks)
    except KeyboardInterrupt:
        print("\n已停止，下次双击会接着做。")
        return
    finally:
        shutil.rmtree(job.work, ignore_errors=True)
    say("完成，用时 %d 分钟。%s%s" % ((time.monotonic() - since) / 60 + 1, done,
                                 "，新成品共 %.1f GB。" % total if total else "。"))
    if friends:
        print("队友 / 朋友的 %d 个没剪。" % len(friends))
    if not only_scan:
        print("成品在 %s，截图和清单在里面的 _check 文件夹。" % out)


def main():
    conf, flags = files.settings(), [a for a in sys.argv[1:] if a.startswith("--")]
    given = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = os.path.abspath(given[0] if given else conf["captures"] or os.path.dirname(files.ROOT))
    store = os.path.join(files.ROOT, conf["store"])
    os.makedirs(store, exist_ok=True)
    print("Valorant 击杀高光自动剪辑（原画质，原片不会改动）\n")
    lock = files.only_one(os.path.join(store, "running.lock"))
    if not lock:
        print("已经有一个窗口在跑了。等它做完，或者关掉它再双击。")
        return
    with lock:
        stay_awake()
        everything(base, conf, flags, store)
