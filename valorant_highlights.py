# -*- coding: utf-8 -*-
"""
Valorant 击杀高光自动剪辑（无损，不重新编码）

    python valorant_highlights.py [录像文件夹] [--named | --all | --scan]

做法：读录像 -> 认右上角击杀提示里带黄边的“自己的击杀” -> 按回合分组
     -> 挑出最精彩的那一回合 -> 去掉中间没动静的部分 -> 原画质拼成一个视频
原片只读，不会改动或删除。各部分的代码在 clipper 文件夹里。
"""
from clipper.ffmpeg import bootstrap

bootstrap()
from clipper.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
