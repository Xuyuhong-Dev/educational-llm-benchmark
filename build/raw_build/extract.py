# -*- coding: utf-8 -*-
"""第 2 步：从整理好的 corpus_clean 里提取题目。

只读 `corpus_clean/<学科>/<月份>/<考试名>/meta.json` 与同目录的 `03_合并.docx`，
答案直接取 meta 里的 `answers`（由第 1 步从答案文件/解析版解析得到）。
返回内存中的题目列表，由 pipeline 统一导出，不再单独写 dataset/。
"""
from __future__ import annotations

import collections
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import List, Optional, Tuple

from raw_build import config, corpus, parser, schema
from raw_build.gates import check


def collect_tasks(clean_dir: str, limit: Optional[int],
                  subject: Optional[str] = None) -> List[str]:
    metas = []
    for dirpath, _dirs, files in os.walk(clean_dir):
        if "meta.json" not in files:
            continue
        path = os.path.join(dirpath, "meta.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            continue
        if subject and meta.get("subject") != subject:
            continue
        if "未配答案" in dirpath.split(os.sep) and not meta.get("answers"):
            # 未配答案的场次只有被补过答案（meta.answers 非空）才纳入
            continue
        metas.append((path, meta.get("subject")))
    metas.sort()
    if limit:
        out, seen = [], collections.Counter()
        for m, subj in metas:
            if seen[subj] < limit:
                out.append(m)
                seen[subj] += 1
        return out
    return [m for m, _ in metas]


def process(meta_path: str) -> dict:
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)
    subject = meta["subject"]
    out = {"subject": subject, "skip": None, "items": [], "gates": {}, "parsed": 0}

    paper_path = os.path.join(os.path.dirname(meta_path), "03_合并.docx")
    if not os.path.exists(paper_path):
        paper_path = os.path.join(os.path.dirname(meta_path), "01_试卷.docx")
    if not os.path.exists(paper_path):
        out["skip"] = "missing_paper"
        return out
    try:
        lines = corpus.extract_docx(paper_path)
    except Exception:
        out["skip"] = "unreadable"
        return out
    if sum(len(t) for t, _ in lines) < 200:
        out["skip"] = "no_text"
        return out

    questions = parser.parse_paper(lines)
    if not questions:
        out["skip"] = "no_question"
        return out
    out["parsed"] = len(questions)

    keys = {int(k): v for k, v in (meta.get("answers") or {}).items()}
    gates = collections.Counter()
    items = []
    for q in questions:
        item = {
            "subject": subject,
            "source_paper": meta.get("exam_name", ""),
            "source_file": meta.get("paper", ""),
            "month": meta.get("month", ""),
            "question": q["stem"],
            "A": q["opts"].get("A", ""), "B": q["opts"].get("B", ""),
            "C": q["opts"].get("C", ""), "D": q["opts"].get("D", ""),
            "answer": keys.get(q["num"], ""),
            "answer_source": "原卷" if keys.get(q["num"]) else "",
            "has_image": bool(q["has_image"]),
            "num": q["num"],
        }
        reason = check(item)
        if reason:
            gates[reason] += 1
            continue
        items.append(item)
    out["items"] = items
    out["gates"] = dict(gates)
    return out


def run(limit: Optional[int] = None, workers: int = 8,
        clean_dir: Optional[str] = None,
        subject: Optional[str] = None) -> Tuple[List[dict], dict]:
    """执行提题，返回 (最终题目列表, 统计)。"""
    clean_dir = clean_dir or config.CLEAN_DIR
    subjects = [subject] if subject else config.SUBJECTS
    t0 = time.time()
    metas = collect_tasks(clean_dir, limit, subject)
    print(f"  待提取考试 {len(metas)} 场")

    stats = {s: collections.Counter() for s in subjects}
    all_items: List[dict] = []

    def consume(res):
        s = res["subject"]
        if res["skip"]:
            stats[s]["skip_" + res["skip"]] += 1
            return
        stats[s]["papers"] += 1
        stats[s]["questions_parsed"] += res["parsed"]
        for k, v in res["gates"].items():
            stats[s]["gate_" + k] += v
        for it in res["items"]:
            stats[s]["passed"] += 1
            all_items.append(it)

    if workers <= 1:
        for m in metas:
            consume(process(m))
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for fut in as_completed([ex.submit(process, m) for m in metas]):
                consume(fut.result())

    all_items.sort(key=lambda x: (config.SUBJECTS.index(x["subject"]), x["month"],
                                  x["source_paper"], x["num"], x["source_file"]))
    deduped, dups = schema.deduplicate(all_items)
    final = schema.sort_for_output(deduped)

    gates = collections.Counter()
    for s in subjects:
        for k, v in stats[s].items():
            if k.startswith("gate_"):
                gates[k[5:]] += v

    per_subject = {}
    for s in subjects:
        st = stats[s]
        per_subject[s] = {
            "papers": st["papers"],
            "parsed": st["questions_parsed"],
            "passed": st["passed"],
            "kept": sum(1 for x in final if x["subject"] == s),
            "skipped": {k[5:]: v for k, v in st.items() if k.startswith("skip_")},
        }

    return final, {
        "per_subject": per_subject,
        "gates": dict(gates),
        "dups": len(dups),
        "elapsed": round(time.time() - t0, 1),
    }
