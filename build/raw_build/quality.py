# -*- coding: utf-8 -*-
"""数据清洗的公共工具：文本归一化、内容键、图片关键词。"""
from __future__ import annotations

import hashlib
import re

WS = re.compile(r"[\s\u3000\xa0]+")
CJK_ALNUM = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")

# 依赖图片的题目：题干/选项里出现这些词，基本可以判定需要看图
IMAGE_KEYWORDS = (
    "如图所示", "如图", "如题图", "题图", "下图", "右图", "左图", "图甲", "图乙", "图丙", "图丁",
    "图1", "图2", "图3", "图4", "图(a)", "图(b)", "图中", "装置图", "结构式如图",
    "晶胞结构", "曲线如图", "图像如图", "流程图", "示意图", "系谱图", "模式图",
)


def norm_ws(text: str) -> str:
    """去掉所有空白（含全角空格、nbsp）。"""
    return WS.sub("", text or "")


def content_len(text: str) -> int:
    """有效字符数：只数中文、字母、数字。"""
    return len(CJK_ALNUM.findall(text or ""))


def content_key(item: dict) -> str:
    """题干 + 四个选项的内容摘要，用于去重。"""
    payload = "|".join(norm_ws(item[k]) for k in ("question", "A", "B", "C", "D"))
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()
