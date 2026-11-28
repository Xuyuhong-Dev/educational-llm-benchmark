# -*- coding: utf-8 -*-
"""第 3 步（组长）：合并三个学科的原卷 → dataset/（2,095 题）

用法：
    python 3_merge.py

只合并三个组交出的原卷，**不碰爬取题库**。
运行前请确认这三个文件都在：
    work/physics/physics.jsonl
    work/chemistry/chemistry.jsonl
    work/biology/biology.jsonl
"""
from __future__ import annotations

import os
import sys

PROJECT = os.path.dirname(os.path.abspath(__file__))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

from raw_build import config          # noqa: E402
from raw_build.pipeline import main   # noqa: E402

# ======== 三个组的结果目录（仓库根目录下的 work/，与分工命令 --dataset-dir work/<学科> 对应）========
WORK_DIRS = [
    os.path.join(config.PROJECT, "work", "physics"),
    os.path.join(config.PROJECT, "work", "chemistry"),
    os.path.join(config.PROJECT, "work", "biology"),
]
OUT_DIR = config.DATASET_DIR          # 合并结果写到 dataset/
# =================================


if __name__ == "__main__":
    print("=" * 68)
    print("第 3 步  合并原卷（组长）")
    for d in WORK_DIRS:
        print(f"  输入：{d}")
    print(f"  输出：{OUT_DIR}")
    print("=" * 68)

    missing = []
    for d, name in zip(WORK_DIRS, ("physics", "chemistry", "biology")):
        p = os.path.join(d, f"{name}.jsonl")
        if not os.path.isfile(p):
            missing.append(p)
    if missing:
        print("缺少这些文件，先让对应小组跑完第 2 步：")
        for p in missing:
            print(f"  - {p}")
        sys.exit(2)

    sys.exit(main(["--merge", *WORK_DIRS, "--no-open", "--dataset-dir", OUT_DIR]))
