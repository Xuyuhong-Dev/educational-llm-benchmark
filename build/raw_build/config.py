# -*- coding: utf-8 -*-
"""全局配置：路径、学科与开放题库来源。

默认值全部指向仓库内相对路径，不用改代码就能跑；需要换位置时用环境变量
（优先级：命令行参数 > 环境变量 > 本文件默认值）：

    PAPER_ROOT     原始题库根目录（doc/docx/pdf 的真题包）
    CLEAN_DIR      整理产物目录（corpus_clean/）
    DATASET_DIR    数据集输出目录（默认仓库根目录的 dataset/）
    OPEN_SOURCES   开放题库文件/目录，多个用 os.pathsep 分隔
    INCLUDE_OPEN   设为 0 等同 --no-open
"""
from __future__ import annotations

import os

HERE = os.path.dirname(os.path.abspath(__file__))       # build/raw_build
BUILD_ROOT = os.path.dirname(HERE)                      # build
PROJECT = os.path.dirname(BUILD_ROOT)                   # 仓库根目录

# 原始题库：把真题包放到 build/raw_papers/ 下，或用 PAPER_ROOT 指到任意位置
PAPER_ROOT = os.environ.get("PAPER_ROOT") or os.path.join(BUILD_ROOT, "raw_papers")
# 整理产物（可重建，已在 .gitignore 中忽略）
CLEAN_DIR = os.environ.get("CLEAN_DIR") or os.path.join(BUILD_ROOT, "corpus_clean")
# 数据集输出：默认写回仓库根目录的 dataset/，重跑即覆盖已发布的数据
DATASET_DIR = os.environ.get("DATASET_DIR") or os.path.join(PROJECT, "dataset")

# 题库索引缓存（自动生成，可随时重建）
INDEX_PATH = os.path.join(HERE, "corpus_index.jsonl")

# 开放题库：把爬取/下载的 jsonl 放到 build/open_sources/ 下，或用 OPEN_SOURCES 指到任意位置
_DEFAULT_OPEN = [os.path.join(BUILD_ROOT, "open_sources")]
_env_open = os.environ.get("OPEN_SOURCES")
OPEN_SOURCES = [p for p in _env_open.split(os.pathsep) if p] if _env_open else list(_DEFAULT_OPEN)

# 默认并入公开题库（百度题库 / Cooco 等）。
# 想只收原卷时设 INCLUDE_OPEN=0，或运行 run.py 时加 --no-open。
INCLUDE_OPEN = os.environ.get("INCLUDE_OPEN", "1") == "1"

SUBJECTS = ["高中物理", "高中化学", "高中生物"]
PREFIX = {"高中物理": "physics", "高中化学": "chemistry", "高中生物": "biology"}

# 命令行里可以用全称、简称或英文前缀
SUBJECT_ALIASES = {
    "高中物理": "高中物理", "物理": "高中物理", "physics": "高中物理",
    "高中化学": "高中化学", "化学": "高中化学", "chemistry": "高中化学",
    "高中生物": "高中生物", "生物": "高中生物", "biology": "高中生物",
}


def resolve_subject(text):
    """把命令行输入的学科名统一成 `高中物理/高中化学/高中生物`。"""
    key = (text or "").strip()
    if key in SUBJECT_ALIASES:
        return SUBJECT_ALIASES[key]
    for alias, full in SUBJECT_ALIASES.items():
        if alias in key:
            return full
    return None
