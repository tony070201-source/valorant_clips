# -*- coding: utf-8 -*-
"""命令行：python valorant_highlights.py [录像文件夹或者一个录像] [--named | --all | --scan] [--dry-run]

分三步：认出每个录像里的击杀（认过的存着，不用再读原片）-> 算好要剪多少、放不放得下 -> 剪。
每一步都是几个进程一起干，显卡和 CPU 一起用。
"""
import argparse
import csv
import os
import shutil
import signal
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool

from . import files, folders, highlights, scan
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


def alone(call, args):
    """用一个单独的进程做一件事，它自己崩了也不连累别的"""
    with ProcessPoolExecutor(1, initializer=settle) as pool:
        try:
            return pool.submit(attempt, call, *args).result()
        except BrokenProcessPool:
            return Failed("处理它的进程意外退出了，可能是内存不够")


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
                        waiting[pool.submit(attempt, call, *todo[-1][1:])] = todo[-1]
                        todo.pop()
                    if not waiting:
                        return
                    for f in wait(waiting, return_when=FIRST_COMPLETED).done:
                        if isinstance(f.exception(), BrokenProcessPool):
                            raise f.exception()
                        yield waiting.pop(f)[0], attempt(f.result)
            except BrokenProcessPool:
                pass
        # 有一个进程意外没了，当时一起在做的都断了。不知道是哪个弄的，一个一个重新做，再接着做剩下的
        while waiting:
            f, (name, *args) = waiting.popitem()
            yield name, alone(call, args) if isinstance(f.exception(), BrokenProcessPool) else attempt(f.result)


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

    def write(self, seconds=.5):
        """先写到旁边再换过去，写到一半关掉也不会弄丢原来的。表格软件开着它时写不进去，返回 False，下次再写"""
        if self.dirty:
            try:
                with open(self.path + ".part", "w", newline="", encoding="utf-8-sig") as f:
                    csv.writer(f).writerows([self.HEAD] + [self.rows[k] for k in sorted(self.rows)])
                files.patiently(os.replace, self.path + ".part", self.path, seconds=seconds)
            except OSError:
                files.remove(self.path + ".part")
                return False
            self.dirty = False
        return True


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
    for name, r in together(highlights.look, [(scan.stem(p), p, named, job, keep) for p, named in todo]):
        out[name], n = r, len(out) + 1
        bad = isinstance(r, Failed)
        if bad or r.did == "读了一遍原片" or n % 20 == 0 or n == len(todo):
            say("  [%d/%d] %s  %s%s" % (n, len(todo), name, "出错：" + r if bad else r.why or r.did,
                                        left(since, n, len(todo) - n)))
    return out


def leave_out_repeated(todo, have, looks, job):
    """同一段存了好几遍的，只剪一份，别的在 looks 里改成不剪"""
    mine = [(p, named, False) for p, named in todo if getattr(looks[scan.stem(p)], "seconds", 0)]
    done = [(p, named, True) for p, named in have]
    rows = Report(os.path.join(job.check, "report.csv")).rows
    failed = {name for name, row in rows.items() if row[1] == "出错"}
    for name, better in highlights.repeated(mine + done, job.store, job.conf, failed).items():
        looks[name] = highlights.Look(looks[name].did, why="和 %s 是同一段，只剪那一个" % better)


def sort_out(todo, have, job, say):
    """成品要分文件夹的，剪之前先做两件事：给没见过的名字起一个，把以前剪好、还没分的分进去"""
    there = highlights.made(job.out)
    loose = [x for x in have if not all(map(os.path.dirname, highlights.finished(scan.stem(x[0]), job.out, there)))]
    old = [x for x in loose if not scan.stored(x[0], job.store)]
    if old:
        say("以前剪好的有 %d 个录像要重新认一遍，才知道放哪个文件夹" % len(old))
        look_at_all(old, job, say)
    if "account" in job.conf["folders"]:
        taken = {d for p in there.values() for d in p.split(os.sep)}           # 改了名字的，以前的文件夹可能还在
        for name in folders.meet([p for p, _ in todo + loose], job.store, job.conf["accounts"], taken):
            say("  有个没见过的名字，先叫“%s”。想改名字看 %s" % (name, os.path.join(job.store, "accounts.txt")))
    counts = map(sum, zip((0, 0, 0), *(highlights.tidy(p, named, job) for p, named in loose)))
    for n, what in zip(counts, ("分进了文件夹", "移不动，可能正开着看，下次再分",
                                "留在外面：是按以前的设置剪的，或者文件夹里已经有一个同名的")):
        if n:
            say("以前剪好的 %d 个%s" % (n, what))


def write_plan(path, looks):
    """--dry-run：打算剪什么，写成一张表"""
    rows = [[name, r.kinds, "%.0f" % r.seconds, "%.2f" % r.gb, r.why] if isinstance(r, highlights.Look) else
            [name, "", 0, 0, "出错：" + r] for name, r in sorted(looks.items())]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([["录像", "高光", "秒", "GB", "不剪的原因"]] + rows)


def cut_all(todo, job, say, looks, only_plan=False, done=()):
    """第二、三步：算一算有多大，然后剪。done 是以前就剪好的。返回最后那句话：各种结果有几个，剪出了几个、多大"""
    todo = [(p, named) for p, named in todo if getattr(looks[scan.stem(p)], "seconds", 0)]
    want = [looks[scan.stem(p)] for p, _ in todo]
    free = shutil.disk_usage(job.work).free / 1e9
    say("第 2 步：从 %d 个录像里剪 %d 个，一共 %.0f 分钟，大约 %.0f GB。磁盘还剩 %.0f GB" % (
        len(todo), sum(x.files for x in want), sum(x.seconds for x in want) / 60, sum(x.gb for x in want), free))
    if only_plan:
        path = os.path.join(job.store, "plan.csv")
        write_plan(path, looks)
        return "只算了算，没有剪。清单在 %s" % path
    if job.conf["folders"]:
        sort_out(todo, list(done), job, say)
    if sum(x.gb for x in want) > free - RESERVE_GB:
        say("  放不下全部。会先剪改过名的，剪到磁盘只剩 %d GB 就停；腾出地方再双击会接着剪" % RESERVE_GB)

    report = Report(os.path.join(job.check, "report.csv"))
    for name, r in looks.items():
        if isinstance(r, Failed):
            report.put(name, Result("出错", note=r))
        elif r.why:
            report.put(name, Result("没剪", note=r.why))
    unlisted = [(scan.stem(p), p, named, job) for p, named in done if scan.stem(p) not in report.rows]
    for name, r in together(highlights.recall, unlisted):
        if not isinstance(r, Failed):
            report.put(name, r)
    report.write()

    def full():
        return shutil.disk_usage(job.work).free < RESERVE_GB * 1e9
    say("第 3 步：剪")
    count, made, total, n, since = {}, 0, 0.0, 0, time.monotonic()
    for name, r in together(highlights.do_one, [(scan.stem(p), p, named, job) for p, named in todo], full):
        r = Result("出错", note=r) if isinstance(r, Failed) else r
        report.put(name, r)
        count[r.state], made, total, n = count.get(r.state, 0) + 1, made + r.files, total + r.gb, n + 1
        what = "%d 杀 %.0f 秒 %.2f GB" % r[1:4] + "，%d 个" % r.files * (r.files > 1) if r.state == "剪好" else r.note
        say("  [%d/%d] %s  %s  %s%s" % (n, len(todo), name, r.state, what, left(since, n, len(todo) - n)))
        report.write()
    if n < len(todo):
        say("磁盘剩余不到 %d GB，先停在这里，还有 %d 个录像没剪。" % (RESERVE_GB, len(todo) - n))
    if not report.write(30):
        say("report.csv 被别的软件占着，没写进去。关掉那个软件再双击一次就会补上。")
    return ("，".join("%s %d 个录像" % x for x in count.items()) or "没有新的要剪") + (
        "，新成品 %d 个，共 %.1f GB" % (made, total) if made else "")


# ---------------------------------------------------------------- 从头到尾
def ask(named, unnamed):
    """双击运行时在窗口里问：要不要连没改过名的一起剪。名字是脚本起的也在里面，所以说“自己改过名的”和“别的”"""
    print("  1 = 只剪你自己改过名的 %d 个" % len(named))
    print("  2 = 全部都剪，再从别的 %d 个里挑高光" % len(unnamed))
    return input("\n输入 1 或 2 再按回车（直接回车 = 2）：").strip() != "1"


def stay_awake():
    """跑的时候别让电脑睡眠，程序结束自动恢复"""
    if IS_WIN:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)


def options():
    p = argparse.ArgumentParser(description="从 Valorant 录像里剪出击杀高光。原画质，原片不会改动。不写选项就在窗口里问。")
    p.add_argument("path", nargs="?", help="录像文件夹，或者单独一个录像；不写就用 local_config.json 里的 captures")
    which = p.add_mutually_exclusive_group()
    which.add_argument("--named", action="store_true", help="只剪自己改过名的")
    which.add_argument("--all", action="store_true", help="别的也挑高光来剪")
    which.add_argument("--scan", action="store_true", help="不剪，只把识别要用的小图存下来")
    p.add_argument("--dry-run", action="store_true", help="不剪，只列出会剪什么、有多大")
    return p.parse_args()


def find(path, conf, scripted=()):
    """返回 (录像文件夹, 改过名的, 没改过名的, 名字里有 skip_words 不剪的)。scripted 是 files.given()"""
    if not os.path.isfile(path):
        for m in conf["more_captures"]:
            if not os.path.isdir(m):
                print("找不到 %s，这次先不管那里的录像。" % m)
        return (path,) + files.collect([path] + conf["more_captures"], conf["skip_words"], scripted)
    named = not files.automatic(os.path.basename(path), scripted)
    return files.home_of(path, conf), [path] * named, [path] * (not named), []


def everything(path, conf, opt, store):
    """从找录像到剪完。path 是录像文件夹，或者单独一个录像"""
    base, named, unnamed, skipped = find(path, conf, files.given(store))
    if not named and not unnamed:
        print("在 %s 里没找到 Valorant 录像。" % base)
        return
    if not (opt.named or opt.all or opt.scan or os.path.isfile(path)):
        opt.named = not ask(named, unnamed)
    todo = [(p, True) for p in named] + [(p, False) for p in unnamed if not opt.named]
    out = os.path.abspath(os.path.join(base, conf["output"]))
    check = os.path.join(out, "_check")
    look_only = opt.scan or opt.dry_run
    if not look_only:
        os.makedirs(check, exist_ok=True)
    have = []
    if not opt.scan and os.path.isdir(out):                  # 有成品的不重剪
        there = highlights.made(out)
        have = [x for x in todo if highlights.finished(scan.stem(x[0]), out, there)]
        todo = [x for x in todo if x not in have]
    job = highlights.Job(out, check, store, files.workdir(base, base if look_only else out), conf)
    say = Log(os.path.join(store, "log.txt"))
    since = time.monotonic()
    say("\n开始，共 %d 个。窗口最小化就行；想停就直接关掉，下次双击会接着做。" % len(todo))
    try:
        say("第 1 步：认出击杀，%d 个录像" % len(todo))
        looks = look_at_all(todo, job, say, opt.scan)
        if opt.scan:
            done = "出错 %d 个" % sum(isinstance(r, Failed) for r in looks.values())
        else:
            leave_out_repeated(todo, have, looks, job)
            done = cut_all(todo, job, say, looks, opt.dry_run, have)
    except KeyboardInterrupt:
        print("\n已停止，下次双击会接着做。")
        return
    finally:
        shutil.rmtree(job.work, ignore_errors=True)
    say("完成，用时 %d 分钟。%s。" % ((time.monotonic() - since) / 60 + 1, done))
    if skipped:
        print("名字里有 skip_words 的 %d 个没剪（队友、朋友的，或者你说过不要的）。" % len(skipped))
    if not look_only:
        print("成品在 %s，截图和清单在里面的 _check 文件夹。" % out)


def main():
    conf, opt = files.settings(), options()
    if opt.path and os.path.isdir(opt.path):                 # 指定了文件夹，就只看那一个
        conf["more_captures"] = []
    path = os.path.abspath(opt.path or conf["captures"] or os.path.dirname(files.ROOT))
    store = os.path.abspath(os.path.join(files.ROOT, conf["store"]))
    os.makedirs(store, exist_ok=True)
    print("Valorant 击杀高光自动剪辑（原画质，原片不会改动）\n")
    lock = files.only_one(os.path.join(store, "running.lock"))
    if not lock:
        print("已经有一个窗口在跑了。等它做完，或者关掉它再双击。")
        return
    with lock:
        stay_awake()
        everything(path, conf, opt, store)
