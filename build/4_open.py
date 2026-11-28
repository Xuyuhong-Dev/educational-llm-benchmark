# -*- coding: utf-8 -*-
"""第 4 步（组长）：在原卷数据集上叠加爬取题库 → 3,290 题

用法：
    python 4_open.py

前提：已经跑过 3_merge.py，dataset/science_bench.jsonl 存在。
这一步是幂等的，重复运行不会重复计数。
"""
from __future__ import annotations

import os
import sys

PROJECT = os.path.dirname(os.path.abspath(__file__))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

from raw_build import config          # noqa: E402
from raw_build.pipeline import main   # noqa: E402

# ======== 爬取题库位置（有多个就都写进来） ========
OPEN_SOURCES = list(config.OPEN_SOURCES)
DATASET_DIR = config.DATASET_DIR      # 与 3_merge.py 输出一致
# =================================================


if __name__ == "__main__":
    print("=" * 68)
    print("第 4 步  叠加爬取题库（组长）")
    for p in OPEN_SOURCES:
        print(f"  输入：{p}")
    print(f"  数据集：{DATASET_DIR}")
    print("=" * 68)
    sys.exit(main(["--open-only", "--dataset-dir", DATASET_DIR,
                   "--open-src", *OPEN_SOURCES]))
