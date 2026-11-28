# -*- coding: utf-8 -*-
"""第 3 步：把开放题库里「无图、单选、中文」的物理/化学题并进数据集。

流程：
    1) 读取各开放题库的 high_school_*.jsonl
    2) 过滤：单选 / 无图 / 中文 / 排版损坏 / 选项异常
    3) 再过一遍与原卷完全相同的质量闸门
    4) 返回题目列表，由 pipeline 与原卷题目合并去重后统一导出
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re
import unicodedata

from raw_build.gates import check

SUBJECT_CN = {"物理": "高中物理", "化学": "高中化学", "生物": "高中生物"}

# 来源展示名 = 基础名 + 学科，保证同一来源在不同学科下不会混在一起
SOURCE_BASE = {
    "ceval": "C-Eval",
    "cmmlu": "CMMLU",
    "k12stem": "K12-STEM",
    "gaokao": "GAOKAO-Bench",
    "gaokao_bench": "GAOKAO-Bench",
    "gaokao_rain": "GAOKAO-Rain",
    "baidu_tiku": "百度题库",
    "agieval": "AGIEval",
    "multiphysics": "Multi-Physics",
    "mmlu": "MMLU",
}
# 历史产物里物理的 GAOKAO 标签是「GAOKAO-Bench 物理」，保持不变
LEGACY_LABELS = {
    ("gaokao", "高中物理"): "GAOKAO-Bench 物理",
    ("gaokao_bench", "高中物理"): "GAOKAO-Bench 物理",
}
# 只剩全英文的 mmlu 需要整源屏蔽；k12stem 的坏数据由下面的排版/选项规则过滤
BLOCKED_SOURCES = {"mmlu"}

TAG_RE = re.compile(r"<[^<>]{1,80}>")
SPACE_RE = re.compile(r"[\s\u3000\xa0]+")
TRUNC_TAIL = ("分", "示", "别", "下列", "以下")
RADICAL_MAP = str.maketrans({
    "\u2ecb": "车", "\u2ec6": "角", "\u2ed3": "长", "\u2ee2": "马",
    "\u2edc": "飞", "\u2edb": "风", "\u2ec4": "西", "\u2ec5": "见",
})

# 表格/排版损坏的痕迹（多见于把 LaTeX 表格直接当文本抓下来）
LAYOUT_JUNK = ("tabular", "arrayl", "\\array", "|c|", "begin{array}")
# 只匹配 HTML 残留，不能把数学里的 a>b / c<d 误判成标签
MARKUP_RE = re.compile(
    r"</|<\s*(?:br|p|div|span|img|table|tr|td|sub|sup|a|b|i|u)\b|&nbsp;|&lt;|&gt;",
    re.I)
# 选项里混入下一题的题号，说明切题失败
QMARK_RE = re.compile(r"[（(]\s*\d{1,2}\s*[）)]")
LETTER_OPTS = {"A", "B", "C", "D"}


def label_of(src: str, subject_cn: str) -> str:
    if src == "cooco":
        return f"Cooco {subject_cn}"
    legacy = LEGACY_LABELS.get((src, subject_cn))
    if legacy:
        return legacy
    return f"{SOURCE_BASE.get(src, src)} {subject_cn}"


def _bad_layout(text: str) -> bool:
    return any(k in (text or "") for k in LAYOUT_JUNK)


def _strip_prefixes(stem: str, texts, opts):
    """去掉“问题：”和选项前的“(A)”这类冗余前缀。"""
    stem = re.sub(r"^问题\s*[：:]\s*", "", stem)
    cleaned = []
    for opt, text in zip(opts, texts):
        label = opt.get("label") or ""
        cleaned.append(re.sub(rf"^[（(]\s*{label}\s*[）)]\s*", "", text))
    return stem, cleaned


def clean(text: str) -> str:
    """全角/兼容字/部首字符归一 + 去 HTML 标签 + 压空白。"""
    text = unicodedata.normalize("NFKC", text or "").translate(RADICAL_MAP)
    text = TAG_RE.sub("", text)
    text = text.replace("\u3000", " ").replace("\xa0", " ")
    return SPACE_RE.sub(" ", text).strip()


def discover(paths):
    """把文件/目录统一成 jsonl 列表。"""
    out = []
    for p in paths:
        if os.path.isfile(p):
            out.append(p)
        elif os.path.isdir(p):
            out.extend(sorted(glob.glob(os.path.join(p, "high_school_*.jsonl"))))
            out.extend(sorted(glob.glob(os.path.join(p, "**", "high_school_*.jsonl"), recursive=True)))
        else:
            print(f"  ⚠️  找不到 {p}，跳过")
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def load_open(paths, include_blocked: bool = False, subject: str = None):
    """读取并过滤开放题库，返回 (题目列表, 过滤统计)。"""
    stats = collections.Counter()
    items = []
    files = discover(paths)
    if files:
        print("  读取: " + ", ".join(os.path.basename(f) for f in files))

    for path in files:
        with open(path, encoding="utf-8") as f:
            rows = [json.loads(l) for l in f if l.strip()]
        for r in rows:
            src_name = r.get("source", "")
            subject_cn = SUBJECT_CN.get(r.get("subject", ""), "")
            if subject and subject_cn != subject:
                continue
            stats["total"] += 1
            if not subject_cn:
                stats["skip_subject"] += 1
                continue
            if src_name in BLOCKED_SOURCES and not include_blocked:
                stats[f"skip_source_{src_name}"] += 1
                continue

            ans = (r.get("answer") or "").strip().upper()
            if r.get("choice_type") != "single" or len(ans) != 1 or ans not in "ABCD":
                stats["skip_multi_choice"] += 1
                continue

            stem = clean(r.get("stem_text") or "")
            opts = r.get("options") or []
            if "[[IMG:" in stem or any("[[IMG:" in (o.get("text") or "") for o in opts):
                stats["skip_image"] += 1
                continue
            if len(opts) != 4 or [o.get("label") for o in opts] != ["A", "B", "C", "D"]:
                stats["skip_option_shape"] += 1
                continue
            texts = [clean(o.get("text") or "") for o in opts]
            stem, texts = _strip_prefixes(stem, texts, opts)
            if any(not t for t in texts):
                stats["skip_empty_option"] += 1
                continue
            if any(MARKUP_RE.search(t) for t in texts + [stem]):
                stats["skip_markup"] += 1
                continue
            if _bad_layout(stem) or any(_bad_layout(t) for t in texts):
                stats["skip_layout"] += 1
                continue
            if all(t in LETTER_OPTS for t in texts):
                stats["skip_letter_option"] += 1
                continue
            if any(QMARK_RE.search(t) for t in texts):
                stats["skip_merged_option"] += 1
                continue
            if stem.endswith(TRUNC_TAIL):
                stats["skip_truncated_stem"] += 1
                continue

            item = {
                "subject": subject_cn,
                "source_paper": label_of(src_name, subject_cn),
                "source_file": r.get("raw_html_path") or f"open_sources/{src_name}",
                "month": "开放题库",
                "question": stem,
                "A": texts[0], "B": texts[1], "C": texts[2], "D": texts[3],
                "answer": ans,
                "answer_source": "原卷",   # 开放题库同样爬自原卷
                "has_image": False,
                "num": r.get("question_number") or 0,
            }
            reason = check(item)
            if reason:
                stats["gate_" + reason] += 1
                continue
            stats["passed"] += 1
            stats["passed_" + subject_cn] += 1
            items.append(item)
    return items, stats


def merge(base_items, open_items):
    """原卷题目 + 开放题库题目：先合并再统一去重。"""
    merged = list(base_items) + list(open_items)
    merged.sort(key=lambda x: (x["subject"], x["month"] != "原卷", x["source_paper"], x["num"]))
    return merged
