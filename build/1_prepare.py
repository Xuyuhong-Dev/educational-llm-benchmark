# -*- coding: utf-8 -*-
"""第 1 步（组长执行一次）：整理原始题库 → corpus_clean/

用法：
    python 1_prepare.py

只做"整理材料"这一件事，不提取题目、不写 dataset/。
第一次跑约 5 分钟（1373 份卷），之后再跑会跳过已整理过的场次。
"""
from __future__ import annotations

import os
import sys

PROJECT = os.path.dirname(os.path.abspath(__file__))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

from raw_build import config          # noqa: E402
from raw_build.pipeline import main   # noqa: E402

# ======== 需要改路径就改这两行 ========
RAW_ROOT = config.PAPER_ROOT          # 原始题库根目录
CLEAN_DIR = config.CLEAN_DIR          # 语料输出目录
# =====================================


if __name__ == "__main__":
    print("=" * 68)
    print("第 1 步  整理原始题库 → corpus_clean/（组长执行一次）")
    print(f"  原始题库：{RAW_ROOT}")
    print(f"  输出语料：{CLEAN_DIR}")
    print("=" * 68)
    sys.exit(main(["--prepare-only", "--raw-root", RAW_ROOT, "--clean-dir", CLEAN_DIR]))
