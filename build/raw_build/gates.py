# -*- coding: utf-8 -*-
"""质量闸门：一道题能不能进数据集，只在这里判断。"""
from __future__ import annotations

import re
import statistics
from typing import Optional

from raw_build.quality import IMAGE_KEYWORDS, content_len, norm_ws

JUNK_RE = re.compile(r"第\s*[ⅠⅡIⅤV]+\s*卷|非选择题|请点击|答题卡|绝密★|参考答案|"
                     r"第\s*\d+\s*页|共\s*\d+\s*页")
DANGLING = ("、", "，", ",", "：", ":", "（", "(", "＝", "=")
PLACEHOLDER = {"A", "B", "C", "D", "答案A", "答案B", "答案C", "答案D", "略", "无"}


def check(item: dict) -> Optional[str]:
    """返回不合格原因；None 表示通过。"""
    opts = [item[k] for k in ("A", "B", "C", "D")]

    if not all(o.strip() for o in opts):
        return "missing_option"
    if any(o.strip() in PLACEHOLDER for o in opts):
        return "placeholder_option"
    if any(o.strip().endswith(DANGLING) for o in opts):
        return "dangling_option"
    if any(o.strip().endswith("为") for o in opts):
        return "truncated_option"
    if len({norm_ws(o) for o in opts}) < 4:
        return "duplicate_option"

    lens = [content_len(o) for o in opts]
    med = statistics.median(lens)
    if med >= 8 and any(l < 5 and l <= 0.4 * med for l in lens):
        return "truncated_option"

    if content_len(item["question"]) < 6:
        return "short_question"

    blob = item["question"] + " " + " ".join(opts)
    if JUNK_RE.search(blob):
        return "junk_text"
    if "   " in item["question"] or any("   " in o for o in opts):
        return "formula_gap"

    # 图题一律丢弃：既看 docx 里是否真有图片对象，也看文本里是否引用了图（图可能已丢）
    if item.get("has_image") or any(kw in blob for kw in IMAGE_KEYWORDS):
        return "image_dependent"

    ans = item.get("answer") or ""
    if len(ans) > 1:
        return "multi_select"
    if ans not in ("A", "B", "C", "D"):
        return "no_answer"
    return None
