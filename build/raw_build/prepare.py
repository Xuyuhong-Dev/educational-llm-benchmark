# -*- coding: utf-8 -*-
"""第 1 步：整理原始题库。

1) 只保留物化生的 docx（试卷/原卷/解析）；
2) 按「同一场考试」把试卷与答案文件配对；
3) 每场考试建一个目录：原卷/答案复制进去，另生成一份把答案并进去的 `03_合并.docx`；
   找不到答案的单独放进 `未配答案/`。

产物：
    corpus_clean/<学科>/<月份>/<考试名>/{01_试卷.docx,02_答案.docx,03_合并.docx,meta.json}
    corpus_clean/未配答案/<学科>/<月份>/<考试名>/{01_试卷.docx,meta.json}
    corpus_clean/manifest.csv
"""
from __future__ import annotations

import collections
import csv
import json
import os
import shutil
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import List, Optional

import docx as docxlib
from docx.shared import Pt

from raw_build import config, corpus, parser

BAD_CHARS = str.maketrans({c: "_" for c in r'\/:*?"<>|'})


def safe_name(name: str, limit: int = 80) -> str:
    name = name.translate(BAD_CHARS).strip().strip(".")
    return (name[:limit] or "未命名").rstrip(" .")


def _ext(path: str) -> str:
    """Windows 长路径/尾随空格转义，绕开 Win32 路径规范化。"""
    if os.name != "nt":
        return path
    p = os.path.abspath(path)
    return p if p.startswith("\\\\?\\") else "\\\\?\\" + p


def _tmp_path(path: str) -> str:
    return path + f".tmp{os.getpid()}"


def write_json_atomic(path: str, obj) -> None:
    """先写临时文件再替换，避免多进程同时写同一个 meta.json 时内容交错。"""
    tmp = _tmp_path(path)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def copy_atomic(src: str, dst: str) -> None:
    tmp = _tmp_path(dst)
    try:
        shutil.copy2(_ext(src), _ext(tmp))
        os.replace(_ext(tmp), _ext(dst))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def save_docx_atomic(doc, path: str) -> None:
    tmp = _tmp_path(path)
    try:
        doc.save(tmp)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def link_or_copy(src: str, dst: str) -> None:
    """复制原件（不用硬链接，避免用户编辑产物时误改原始题库）。"""
    if os.path.exists(dst):
        return
    copy_atomic(src, dst)


def read_answer_keys(answer_rec, solution_rec):
    """返回 ({题号: 答案}, 来源标签)。"""
    keys, tag = {}, ""
    if answer_rec:
        try:
            if answer_rec["ext"] == ".docx":
                keys = parser.parse_answer_docx(answer_rec["path"])
            else:
                keys = parser.parse_answer_text(corpus.extract_pdf_text(answer_rec["path"], max_pages=2))
            if keys:
                tag = "答案文件"
        except Exception:
            keys = {}
    if not keys and solution_rec:
        try:
            keys = parser.parse_solution_answers(corpus.extract_docx(solution_rec["path"]))
            if keys:
                tag = "解析文件"
        except Exception:
            keys = {}
    return keys, tag


def write_merged(paper_lines, keys, source_label, answer_lines, out_path: str, title: str) -> None:
    """生成「试卷正文 + 参考答案」的合并 Word。"""
    doc = docxlib.Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)

    doc.add_heading(title, level=1)
    for text, _img in paper_lines:
        if text.strip():
            doc.add_paragraph(text.strip())

    doc.add_page_break()
    doc.add_heading("参考答案（自动合并）", level=1)
    if keys:
        nums = sorted(keys)
        table = doc.add_table(rows=2, cols=len(nums) + 1)
        table.style = "Table Grid"
        table.cell(0, 0).text = "题号"
        table.cell(1, 0).text = "答案"
        for i, n in enumerate(nums, 1):
            table.cell(0, i).text = str(n)
            table.cell(1, i).text = keys[n]
        doc.add_paragraph(f"（答案来源：{source_label}，共 {len(keys)} 题）")
    else:
        doc.add_paragraph("（未能从答案文件中解析出选择题答案，请人工补充）")

    if answer_lines:
        doc.add_heading("答案文件原文", level=2)
        for text, _img in answer_lines:
            if text.strip():
                doc.add_paragraph(text.strip())
    save_docx_atomic(doc, out_path)


def process(task) -> dict:
    paper, answer_rec, solution_rec, out_dir = task
    subject, month = paper["subject"], paper["month"]
    exam_dir = safe_name(paper["exam_name"])
    base = os.path.join(out_dir, subject, safe_name(month, 30), exam_dir)
    is_solution = paper["kind"] == "解析"

    # 该场次此前已经整理过、且 meta 里有答案，就不要重新判成"未配答案"
    prev_meta = os.path.join(base, "meta.json")
    if os.path.exists(prev_meta):
        try:
            prev = json.load(open(prev_meta, encoding="utf-8"))
        except Exception:
            prev = {}
        if prev.get("answers"):
            return {"status": "kept", "subject": subject, "exam_name": paper["exam_name"],
                    "answer_count": len(prev["answers"]), "base": base}

    if is_solution:
        try:
            src_lines = corpus.extract_docx(paper["path"])
            keys = parser.parse_solution_answers(src_lines)
        except Exception:
            src_lines, keys = [], {}
        tag = "解析版自带"
    else:
        keys, tag = read_answer_keys(answer_rec, solution_rec)
    if not keys:
        base = os.path.join(out_dir, "未配答案", subject, safe_name(month, 30), exam_dir)

    try:
        os.makedirs(_ext(base), exist_ok=True)
    except OSError:
        os.makedirs(base, exist_ok=True)
    paper_path = os.path.join(base, "01_试卷.docx")
    try:
        link_or_copy(paper["path"], paper_path)
    except OSError as exc:
        return {"status": "copy_failed", "subject": subject, "error": str(exc)[:120]}

    answer_path = None
    if answer_rec and answer_rec["ext"] == ".docx":
        answer_path = os.path.join(base, "02_答案.docx")
        try:
            link_or_copy(answer_rec["path"], answer_path)
        except OSError:
            answer_path = None

    merged_path = None
    if keys:
        merged_path = os.path.join(base, "03_合并.docx")
        try:
            if is_solution:
                qlines = parser.strip_solution_noise(src_lines)
                write_merged(qlines, keys, tag, [], merged_path, paper["exam_name"])
            else:
                paper_lines = corpus.extract_docx(paper["path"])
                answer_lines = corpus.extract_docx(answer_rec["path"]) if (answer_rec and answer_rec["ext"] == ".docx") else []
                write_merged(paper_lines, keys, tag, answer_lines, merged_path, paper["exam_name"])
        except Exception as exc:
            merged_path = None
            return {"status": "merge_failed", "subject": subject, "error": str(exc)[:120]}

    meta = {
        "subject": subject, "month": month, "exam_name": paper["exam_name"],
        "kind": paper["kind"],
        "paper": paper["rel"],
        "answer_file": (answer_rec or {}).get("rel"),
        "solution_file": (solution_rec or {}).get("rel"),
        "answer_source": tag, "answer_count": len(keys),
        "answers": {str(n): keys[n] for n in sorted(keys)},
        "merged": bool(merged_path),
        "paper_path": paper_path, "merged_path": merged_path,
    }
    write_json_atomic(os.path.join(base, "meta.json"), meta)
    return {"status": "ok" if merged_path else "no_answer", "subject": subject,
            "exam_name": paper["exam_name"], "answer_count": len(keys), "base": base}


def _existing_meta(out_dir: str, subject: str, month: str, exam: str):
    """该场考试是否已经整理过（有答案目录或未配答案目录）。"""
    for base in (os.path.join(out_dir, subject, safe_name(month, 30), safe_name(exam)),
                 os.path.join(out_dir, "未配答案", subject, safe_name(month, 30), safe_name(exam))):
        path = os.path.join(base, "meta.json")
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return None
    return None


def build_tasks(cor, limit: Optional[int], out_dir: str,
                subjects: Optional[List[str]] = None) -> List[tuple]:
    """同一场考试只留一份卷，避免多进程往同一个目录并发写。

    如果该场考试之前已经整理过，就继续用 meta 里记录的那份卷，
    保证重复运行不会改变已有结果；否则按路径排序取第一份。
    """
    tasks = []
    per_subject = collections.Counter()
    for subject in (subjects or config.SUBJECTS):
        papers = [r for r in cor.rows if r["subject"] == subject
                  and r["kind"] in ("试题", "原卷", "解析") and r["ext"] == ".docx"]
        papers.sort(key=lambda r: (r["month"], r["exam_name"], r["rel"]))

        groups: "collections.OrderedDict[tuple, list]" = collections.OrderedDict()
        for p in papers:
            key = (safe_name(p["month"], 30), safe_name(p["exam_name"]))
            groups.setdefault(key, []).append(p)

        for (month, exam), group in groups.items():
            if limit and per_subject[subject] >= limit:
                continue
            meta = _existing_meta(out_dir, subject, month, exam)
            chosen = None
            if meta:
                chosen = next((p for p in group if p["rel"] == meta.get("paper")), None)
            if chosen is None:
                chosen = group[0]
            per_subject[subject] += 1
            a, s = cor.candidates(chosen)
            tasks.append((chosen, a, s, out_dir))
    return tasks


def run(limit: Optional[int] = None, workers: int = 8, out_dir: Optional[str] = None,
        rows: Optional[List[dict]] = None,
        subjects: Optional[List[str]] = None) -> dict:
    """执行整理，返回统计。幂等：已有答案的场次会跳过。"""
    out_dir = out_dir or config.CLEAN_DIR
    t0 = time.time()
    cor = corpus.Corpus(rows=rows)
    tasks = build_tasks(cor, limit, out_dir, subjects)

    print(f"  待整理试卷 {len(tasks)} 份 → {out_dir}")
    os.makedirs(out_dir, exist_ok=True)
    results = []
    if workers <= 1:
        for t in tasks:
            results.append(process(t))
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futures = [ex.submit(process, t) for t in tasks]
            for fut in as_completed(futures):
                try:
                    results.append(fut.result())
                except Exception as exc:      # 单份卷失败不影响整批
                    print(f"  ⚠️  一份试卷处理失败：{exc}")
                    results.append({"status": "error", "subject": "", "error": str(exc)[:160]})

    stats = collections.Counter(r["status"] for r in results)
    per_subject = collections.Counter(r["subject"] for r in results if r["status"] == "ok")
    merged_answers = sum(r.get("answer_count", 0) for r in results if r["status"] == "ok")

    with open(os.path.join(out_dir, "manifest.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["学科", "月份", "考试名", "答案题数", "状态", "目录"])
        for r in sorted(results, key=lambda x: (x["subject"], x.get("exam_name", ""))):
            if r["status"] in ("ok", "no_answer"):
                w.writerow([r["subject"], "", r.get("exam_name", ""), r.get("answer_count", 0),
                            r["status"], r.get("base", "")])

    summary = {
        "tasks": len(tasks),
        "status": dict(stats),
        "per_subject": dict(per_subject),
        "answers": merged_answers,
        "elapsed": round(time.time() - t0, 1),
    }
    with open(os.path.join(out_dir, "prepare_stats.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary
