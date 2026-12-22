# -*- coding: utf-8 -*-
"""命令行：python valorant_highlights.py [录像文件夹] [--named | --all | --scan]"""
import csv
import os
import shutil
import sys
import time

from . import files
from .ffmpeg import IS_WIN
from .highlights import do_one

RESERVE_GB = 60           # 磁盘至少留这么多空间，低于就停


def stay_awake():
    """跑的时候别让电脑睡眠，程序结束自动恢复"""
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        except Exception:
            pass


def add_row(report, row):
    """往 report.csv 里加一行。网盘或表格软件占着它时等一等。"""
    def write():
        new = not os.path.exists(report)
        with open(report, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["片段", "结果", "击杀", "秒", "GB", "说明"])
            w.writerow(row)
    files.patiently(write)


def ask(named, unnamed, free):
    size = [sum(os.path.getsize(p) for p in g) / 1e9 for g in (named, unnamed)]
    print("Valorant 击杀高光自动剪辑（原画质，原片不会改动）\n")
    print("  1 = 只剪改过名的 %d 个，成品大约 %d GB" % (len(named), size[0] * .17 + 1))
    print("  2 = 全部都剪：再加没改过名的 %d 个，成品大约 %d GB" % (len(unnamed), sum(size) * .17 + 1))
    print("\n  磁盘还剩 %d GB。少于 %d GB 时会自动停。" % (free, RESERVE_GB))
    if "--all" in sys.argv:
        return "2"
    if "--named" in sys.argv:
        return "1"
    return input("\n输入 1 或 2 再按回车（直接回车 = 1）：").strip() or "1"


def main():
    conf = files.settings()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = os.path.abspath(args[0] if args else conf["captures"] or os.path.dirname(files.ROOT))
    if "--scan" in sys.argv:
        from .scan import main as scan
        return scan(base, *args[1:2])
    named, unnamed, friends = files.collect(base, conf["skip_words"])
    if not named and not unnamed:
        print("在 %s 里没找到 Valorant 录像。" % base)
        return None
    out = os.path.join(base, "Highlights")
    chk = os.path.join(out, "_check")
    os.makedirs(chk, exist_ok=True)
    pick = ask(named, unnamed, shutil.disk_usage(out).free / 1e9)
    todo = [(p, True) for p in named] + ([(p, False) for p in unnamed] if pick == "2" else [])
    stay_awake()
    work = files.workdir(base, out)
    report = os.path.join(chk, "report.csv")
    print("\n开始，共 %d 个。窗口最小化就行；想停就直接关掉，下次双击会接着剪。\n" % len(todo))
    t0, count, total = time.time(), {}, 0.0
    for i, (path, is_named) in enumerate(todo, 1):
        name = os.path.splitext(os.path.basename(path))[0]
        if shutil.disk_usage(out).free < RESERVE_GB * 1e9:
            print("\n磁盘剩余不到 %d GB，先停在这里。" % RESERVE_GB)
            break
        try:
            r = do_one(path, out, chk, work, is_named)
            state, row = r.state, [name, r.state, r.kills, "%.0f" % r.seconds, "%.2f" % r.gb, r.note]
            total += r.gb
        except KeyboardInterrupt:
            print("\n已停止。")
            break
        except Exception as e:
            state, row = "出错", [name, "出错", 0, "0", "0.00", str(e).replace("\n", " ")[:200]]
        count[state] = count.get(state, 0) + 1
        print("[%d/%d] %s  %s" % (i, len(todo), name, state) +
              ("  %s 杀 %s 秒 %s GB" % tuple(row[2:5]) if state == "剪好" else "  " + row[5]), flush=True)
        done = i - count.get("已有", 0)
        if done and done % 10 == 0 and i < len(todo):
            print("        —— 还剩 %d 个，大约 %d 分钟" % (
                len(todo) - i, (time.time() - t0) / done * (len(todo) - i) / 60 + 1), flush=True)
        if state != "已有":
            try:
                add_row(report, row)
            except OSError as e:
                print("        report.csv 写不进去：%s" % e, flush=True)
    try:
        os.rmdir(work)
    except OSError:
        pass
    print("\n完成，用时 %d 分钟。" % ((time.time() - t0) / 60 + 1) +
          "，".join("%s %d 个" % kv for kv in count.items()) + "，新成品共 %.1f GB。" % total)
    if friends:
        print("队友 / 朋友的 %d 个没剪。" % len(friends))
    print("成品在 %s，截图和清单在 _check 文件夹。" % out)
    return None
