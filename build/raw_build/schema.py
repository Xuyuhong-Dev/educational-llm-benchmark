# -*- coding: utf-8 -*-
"""数据集的统一出口：字段定义、去重、排序、导出。

导出的每条记录严格对齐《题目数据集 JSON 收集模板》的 10 个字段：

    question_type / question / img_url / choices / answers /
    grade / subject / source / source_url / meta_data

内部流水线仍用扁平字典（question / A–D / answer / source_paper …），
`to_record()` 负责内→外，`from_record()` 负责外→内（合并、补题库时读回）。
"""
from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Optional, Tuple

from raw_build.config import PREFIX, SUBJECTS
from raw_build.quality import content_key

# 模板规定的字段顺序
COLUMNS = ["question_type", "question", "img_url", "choices", "answers",
           "grade", "subject", "source", "source_url", "meta_data"]

QUESTION_TYPE = "single_choice"
GROUP_NAME = "高中物化生组"

# 内部学科全称 ↔ 模板要求的学科名（物理 / 化学 / 生物）
SUBJECT_SHORT = {"高中物理": "物理", "高中化学": "化学", "高中生物": "生物"}
SUBJECT_FULL = {v: k for k, v in SUBJECT_SHORT.items()}

_GRADE_WORDS = (("高一", 10), ("高二", 11), ("高三", 12))


def _grade_of(item: dict) -> Optional[int]:
    """从试卷名/路径里认年级：高一 10、高二 11、高三 12，认不出填 None。"""
    text = f"{item.get('source_paper', '')} {item.get('source_file', '')}"
    for word, grade in _GRADE_WORDS:
        if word in text:
            return grade
    return None


def _year_of(item: dict) -> Optional[int]:
    """年份：优先取路径里的「YYYY年MM月试卷」，退而取试卷名里的学年区间。"""
    text_file = item.get("source_file", "") or ""
    m = re.search(r"(20\d{2})\s*年\s*\d{1,2}\s*月", text_file)
    if m:
        return int(m.group(1))
    text_paper = item.get("source_paper", "") or ""
    m = re.search(r"(20\d{2})\s*[-—~]\s*20\d{2}", text_paper)
    if m:
        return int(m.group(1))
    m = re.search(r"(20\d{2})年", text_paper)
    return int(m.group(1)) if m else None


def to_record(item: dict, idx: int) -> dict:
    """内部题目 → 模板记录。"""
    subject = item["subject"]
    short = SUBJECT_SHORT.get(subject, subject)
    num = item.get("num")

    source = item["source_paper"]
    if num:
        source = f"{source} 第{num}题"

    meta = {
        "uid": f"{subject}-{idx}",
        "group_name": GROUP_NAME,
        "source_paper": item["source_paper"],
        "source_file": item["source_file"],
        "question_len": len(item["question"]),
    }
    year = _year_of(item)
    if year:
        meta["year"] = year
    if num:
        meta["question_number"] = str(num)

    return {
        "question_type": QUESTION_TYPE,
        "question": item["question"],
        "img_url": None,
        "choices": {"A": item["A"], "B": item["B"], "C": item["C"], "D": item["D"]},
        "answers": [item["answer"]],
        "grade": _grade_of(item),
        "subject": short,
        "source": source,
        "source_url": None,
        "meta_data": meta,
    }


def from_record(rec: dict) -> dict:
    """模板记录 → 内部题目（合并、补题库时读回已导出的文件）。"""
    meta = rec.get("meta_data") or {}
    if not meta and not rec.get("choices"):
        return rec                                  # 已经是内部格式
    choices = rec.get("choices") or {}
    answers = rec.get("answers") or []
    subject = rec.get("subject", "")
    # 回读时还原原题号，保证「分工导出 → 合并」后题号不丢
    num = meta.get("num") or 0
    if not num:
        try:
            num = int(meta.get("question_number"))
        except (TypeError, ValueError):
            num = 0
    return {
        "subject": SUBJECT_FULL.get(subject, subject),
        "source_paper": meta.get("source_paper") or rec.get("source", "") or "",
        "source_file": meta.get("source_file") or "",
        "question": rec.get("question") or "",
        "A": choices.get("A", ""), "B": choices.get("B", ""),
        "C": choices.get("C", ""), "D": choices.get("D", ""),
        "answer": answers[0] if answers else "",
        # 内部字段，导出时不再写回 meta_data（发布的数据集里不含该字段）
        "answer_source": meta.get("answer_source") or "原卷",
        "month": meta.get("month") or "未知",
        "num": num,
    }


def deduplicate(items: List[dict]) -> Tuple[List[dict], List[Tuple[dict, dict]]]:
    """按「题干 + 四选项」的内容摘要去重，保留先出现的一份。"""
    seen: Dict[str, dict] = {}
    kept, dropped = [], []
    for it in items:
        key = content_key(it)
        if key in seen:
            dropped.append((it, seen[key]))
            continue
        seen[key] = it
        kept.append(it)
    return kept, dropped


def sort_for_output(items: List[dict]) -> List[dict]:
    rank = {s: i for i, s in enumerate(SUBJECTS)}
    months = {m: i for i, m in enumerate(sorted({x["month"] for x in items}))}
    return sorted(items, key=lambda x: (rank[x["subject"]], months[x["month"]],
                                        x["source_paper"], x["num"]))


def export(items: List[dict], out_dir: str) -> dict:
    """写出全量与分学科数据集（均为 JSONL，一行一题），返回题数统计。"""
    os.makedirs(out_dir, exist_ok=True)
    records = [to_record(it, i) for i, it in enumerate(items, 1)]

    _write(out_dir, "science_bench", records, renumber=False)

    per = {}
    for subject, prefix in PREFIX.items():
        short = SUBJECT_SHORT[subject]
        sub = [r for r in records if r["subject"] == short]
        _write(out_dir, prefix, sub, renumber=True)
        per[subject] = len(sub)
    return {"total": len(records), "per_subject": per}


def export_subject(items: List[dict], out_dir: str, subject: str) -> dict:
    """单学科导出：只写 <prefix>.jsonl，不写全量表。

    分工时每人只跑自己学科，避免三个人同时覆盖 science_bench.jsonl。
    """
    os.makedirs(out_dir, exist_ok=True)
    records = [to_record(it, i) for i, it in enumerate(items, 1)]
    _write(out_dir, PREFIX[subject], records, renumber=False)
    return {"total": len(records), "per_subject": {subject: len(records)}}


def _write(out_dir: str, name: str, records: List[dict], renumber: bool) -> None:
    rows = [dict(r) for r in records]
    if renumber:
        for i, r in enumerate(rows, 1):
            meta = dict(r.get("meta_data") or {})
            subject = SUBJECT_FULL.get(r.get("subject", ""), r.get("subject", ""))
            meta["uid"] = f"{subject}-{i}"
            r["meta_data"] = meta
    with open(os.path.join(out_dir, f"{name}.jsonl"), "w",
              encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
