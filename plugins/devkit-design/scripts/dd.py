#!/usr/bin/env python3
"""devkit-design 设计空间数据工具的入口。实现在同目录的 dd/ 包里。

跑法：python3 <插件根>/scripts/dd.py --help（Windows 换成 python 或 py -3）
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dd.cli import main  # noqa: E402

if __name__ == '__main__':
    sys.exit(main())
