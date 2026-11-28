# -*- coding: utf-8 -*-
"""一条命令跑完整条流水线：整理材料 → 提取题目 → 并入开放题库 → 导出数据集。

    python run.py                        # 全流程（原卷 + 公开题库）
    python run.py --no-open              # 只做原卷部分
    python run.py --limit 20             # 每学科取 20 场（调试）
    python run.py --skip-prepare         # 复用已有 corpus_clean，只重跑提题与合并
    python run.py --fresh                # 删除 corpus_clean/ 与 dataset/ 后重建
    python run.py --dry-run              # 只统计，不写 dataset/

分工时用这三条：
    python run.py --prepare-only         # 组长：只生成 corpus_clean
    python run.py --subject 高中物理 --skip-prepare --dataset-dir work/physics
    python run.py --merge work/physics work/chemistry work/biology
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import shutil
import time
from datetime import datetime

from raw_build import config, corpus, extract, import_open, prepare, schema
from raw_build.quality import content_key

_REQUIRED = ("subject", "source_paper", "source_file", "question", "A", "B", "C", "D", "answer")

# 开放题库的 source_paper 前缀，用来区分“原卷题”和“开放题库题”
OPEN_PREFIXES = ("C-Eval", "CMMLU", "GAOKAO-Bench", "Cooco", "Multi-Physics",
                 "MMLU", "K12-STEM", "百度题库", "AGIEval", "GAOKAO-Rain")


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="python run.py",
        description="高中物化生单选题数据集：整理 → 提取 → 合并 → 导出，一条命令完成。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    ap.add_argument("--raw-root", default=None, help="原始题库根目录")
    ap.add_argument("--clean-dir", default=None, help="整理产物目录")
    ap.add_argument("--dataset-dir", default=None, help="数据集输出目录")
    ap.add_argument("--open-src", nargs="+", default=None, help="开放题库文件或目录")
    ap.add_argument("--limit", type=int, default=None, help="每学科最多处理多少场（调试用）")
    ap.add_argument("--workers", type=int, default=8, help="并行进程数")
    ap.add_argument("--no-open", action="store_true", help="跳过开放题库，只导出原卷部分")
    ap.add_argument("--skip-prepare", action="store_true", help="复用已有 corpus_clean，跳过整理")
    ap.add_argument("--rebuild-index", action="store_true", help="强制重建题库索引")
    ap.add_argument("--fresh", action="store_true", help="先删除 corpus_clean/ 与 dataset/")
    ap.add_argument("--dry-run", action="store_true", help="不写 dataset/，只打印统计")

    # 分工用
    ap.add_argument("--subject", default=None,
                    help="只处理一个学科：高中物理/高中化学/高中生物（或 physics/chemistry/biology）")
    ap.add_argument("--prepare-only", action="store_true", help="只整理 corpus_clean，不提取、不导出")
    ap.add_argument("--merge", nargs="+", default=None, metavar="DIR",
                    help="合并多个学科产物目录（每个目录含 <prefix>.jsonl）为最终数据集")
    ap.add_argument("--open-only", action="store_true",
                    help="在已有原卷数据集上补爬取题库（幂等，可重复运行）")
    return ap.parse_args(argv)


def _rmdir(path: str) -> None:
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)


def corpus_state(clean_dir: str):
    """统计 corpus_clean 现状：有答案 / 缺答案的场次数。"""
    answered = missing = 0
    for dirpath, _dirs, files in os.walk(clean_dir):
        if "meta.json" not in files:
            continue
        try:
            with open(os.path.join(dirpath, "meta.json"), encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            continue
        if meta.get("answers"):
            answered += 1
        else:
            missing += 1
    return answered, missing


# ---------------------------------------------------------------- 报告

def write_report(dataset_dir: str, *, raw_root: str, clean_dir: str, output: dict,
                 index_count, pstats, estats, ostats, final, base_total: int,
                 dups_total: int, elapsed: float, args: argparse.Namespace,
                 subjects) -> str:
    """把三步的统计合成一份报告，写到 <dataset>/pipeline_report.md。"""
    per = estats["per_subject"]
    parsed_total = sum(v["parsed"] for v in per.values())
    passed_total = sum(v["passed"] for v in per.values())
    papers_total = sum(v["papers"] for v in per.values())

    open_count = sum(1 for x in final if x["source_paper"].startswith(OPEN_PREFIXES))
    answers = collections.Counter(x["answer"] for x in final)

    lines = [
        "# 数据集构建报告", "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 题库根目录：`{raw_root}`",
        f"- 整理产物：`{clean_dir}`",
        f"- 输出目录：`{dataset_dir}`",
        f"- 总耗时：{elapsed:.0f} 秒",
        f"- 最终入库：**{output['total']}** 题（"
        + " / ".join(f"{k} {v}" for k, v in output["per_subject"].items()) + "）",
    ]
    if len(subjects) == 1:
        lines.append(f"- 本次为单学科运行：{subjects[0]}，只写出 `{config.PREFIX[subjects[0]]}.*`")
    elif args.limit or args.no_open:
        flags = []
        if args.limit:
            flags.append(f"`--limit {args.limit}`")
        if args.no_open:
            flags.append("`--no-open`")
        lines.append(f"- 本次为调试运行：{'、'.join(flags)}，数字不代表全量结果")
    elif args.skip_prepare:
        lines.append("- 本次复用已有 `corpus_clean`，未重新整理材料")

    lines += ["", "## 1. 漏斗", "", "| 阶段 | 数量 |", "|---|---:|"]
    if index_count is not None:
        lines.append(f"| 题库索引文件（doc/docx/pdf） | {index_count:,} |")
    answered, missing = corpus_state(clean_dir)
    lines += [
        f"| 语料现状：有答案场次 | {answered:,} |",
        f"| 语料现状：缺答案场次（`未配答案/`，不处理） | {missing:,} |",
    ]
    if pstats is not None:
        st = pstats["status"]
        lines += [
            f"| 本次待整理试卷 | {pstats['tasks']:,} |",
            f"| 本次新合并 | {st.get('ok', 0):,} |",
            f"| 本次已有答案、跳过（增量） | {st.get('kept', 0):,} |",
            f"| 本次判定缺答案 | {st.get('no_answer', 0):,} |",
            f"| 本次合并失败 | {st.get('merge_failed', 0):,} |",
            f"| 本次复制失败 | {st.get('copy_failed', 0):,} |",
        ]
        if st.get("error"):
            lines.append(f"| 本次处理异常 | {st['error']:,} |")
    lines += [
        f"| 可解析场次 | {papers_total:,} |",
        f"| 解析出题目 | {parsed_total:,} |",
        f"| 通过质量闸门 | {passed_total:,} |",
        f"| 原卷入库 | {base_total:,} |",
    ]
    if ostats is not None:
        lines.append(f"| 开放题库补入 | {open_count:,} |")
    else:
        lines.append("| 开放题库补入 | 未启用（只收原卷） |")
    lines.append(f"| **最终入库** | **{output['total']:,}** |")

    lines += ["", "## 2. 学科分布", "", "| 学科 | 场次 | 解析题目 | 通过闸门 | 入库 |", "|---|---:|---:|---:|---:|"]
    for s in subjects:
        v = per[s]
        kept = sum(1 for x in final if x["subject"] == s)
        lines.append(f"| {s} | {v['papers']:,} | {v['parsed']:,} | {v['passed']:,} | {kept:,} |")

    lines += ["", "## 3. 质量闸门", "", "| 原因 | 数量 |", "|---|---:|"]
    for k, v in sorted(estats["gates"].items(), key=lambda kv: -kv[1]):
        lines.append(f"| `{k}` | {v:,} |")
    skipped = collections.Counter()
    for s in subjects:
        skipped.update(per[s]["skipped"])
    if skipped:
        lines += ["", "文件级跳过：", ""]
        for k, v in sorted(skipped.items(), key=lambda kv: -kv[1]):
            lines.append(f"- `{k}`：{v} 场")

    lines += ["", "## 4. 开放题库", ""]
    if ostats is None:
        lines.append("未并入公开题库：数据集只收原卷自带答案的题。")
    else:
        open_gates = sum(v for k, v in ostats.items() if k.startswith("gate_"))
        lines += [
            "| 阶段 | 数量 |", "|---|---:|",
            f"| 开放题库总题数 | {ostats['total']:,} |",
            f"| 丢弃：多选 | {ostats.get('skip_multi_choice', 0):,} |",
            f"| 丢弃：含图 | {ostats.get('skip_image', 0):,} |",
            f"| 丢弃：表格/排版损坏 | {ostats.get('skip_layout', 0):,} |",
            f"| 丢弃：选项异常（纯字母/串题） | "
            f"{ostats.get('skip_letter_option', 0) + ostats.get('skip_merged_option', 0):,} |",
            f"| 丢弃：选项缺失/清洗失败 | "
            f"{ostats.get('skip_option_shape', 0) + ostats.get('skip_empty_option', 0) + ostats.get('skip_markup', 0) + ostats.get('skip_truncated_stem', 0):,} |",
            f"| 丢弃：来源不可用（mmlu） | {ostats.get('skip_source_mmlu', 0):,} |",
            f"| 丢弃：质量闸门拦截（占位选项等） | {open_gates:,} |",
            f"| 通过闸门 | {ostats.get('passed', 0):,}"
            f"（物理 {ostats.get('passed_高中物理', 0):,} / 化学 {ostats.get('passed_高中化学', 0):,}） |",
        ]
        by_src = collections.Counter(x["source_paper"] for x in final
                                     if x["source_paper"].startswith(OPEN_PREFIXES))
        if by_src:
            lines += ["", "| 来源 | 题数 |", "|---|---:|"]
            for k, v in by_src.most_common():
                lines.append(f"| {k} | {v:,} |")

    lines += ["", "## 5. 答案与去重", "",
              "| 答案 | 数量 | 占比 |", "|---|---:|---:|"]
    total = max(1, len(final))
    for a in "ABCD":
        n = answers.get(a, 0)
        lines.append(f"| {a} | {n:,} | {n / total:.1%} |")
    lines += [
        "", f"- 原卷内部去重：{estats['dups']:,} 道",
        f"- 并入开放题库后再去重：{dups_total - estats['dups']:,} 道",
        f"- 答案来源：全部为原卷自带答案（开放题库同样爬自原卷），无模型生成",
    ]

    lines += ["", "## 6. 产物", "",
              "| 文件 | 说明 |", "|---|---|",
              "| `science_bench.jsonl` | 全量 3 学科（全量运行时） |",
              "| `physics.jsonl` / `chemistry.jsonl` / `biology.jsonl` | 分学科 |",
              "| `pipeline_report.md` | 本报告 |",
              "| `pipeline_stats.json` | 机器可读统计 |",
              "| `corpus_clean/manifest.csv` | 每场整理结果 |",
              "| `corpus_clean/<学科>/<月份>/<考试名>/` | 试卷、答案、合并稿、meta |"]

    lines += ["", "## 7. 数据格式", "",
              "每行一条记录，字段对齐《题目数据集 JSON 收集模板》：",
              "`question_type` / `question` / `img_url` / `choices` / `answers` / "
              "`grade` / `subject` / `source` / `source_url` / `meta_data`。"]

    path = os.path.join(dataset_dir, "pipeline_report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


# ---------------------------------------------------------------- 合并

def _valid_record(r) -> bool:
    if not isinstance(r, dict):
        return False
    if r.get("answer") not in ("A", "B", "C", "D"):
        return False
    if r.get("subject") not in config.SUBJECTS:
        return False
    return all(isinstance(r.get(k), str) and r[k].strip() for k in _REQUIRED)


def _open_by_subject(open_items):
    """把爬取题库按学科分组，并排成导出顺序（来源 → 题号）。"""
    out = {s: [] for s in config.SUBJECTS}
    for x in open_items:
        if x.get("subject") in out:
            out[x["subject"]].append(x)
    for s in out:
        out[s].sort(key=lambda x: (x["source_paper"], x["num"]))
    return out


def _assemble(base_rows, by_open):
    """原卷行 + 爬取题库行 → 最终顺序（每学科：原卷在前，爬取题库在后）。"""
    records, seen = [], set()
    per = collections.Counter()
    dups = open_added = 0
    for subject in config.SUBJECTS:
        for r in base_rows:
            if r.get("subject") != subject:
                continue
            key = content_key(r)
            if key in seen:
                dups += 1
                continue
            seen.add(key)
            records.append(r)
            per[subject] += 1
        for r in by_open.get(subject, []):
            key = content_key(r)
            if key in seen:
                dups += 1
                continue
            seen.add(key)
            records.append(r)
            per[subject] += 1
            open_added += 1
    return records, per, dups, open_added


def _read_jsonl(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def merge_run(dirs, dataset_dir: str, open_src, with_open: bool = True,
              dry_run: bool = False) -> int:
    """把各学科产物合并成最终数据集：校验 → 去重 → 并入爬取题库 → 统一编号。"""
    t0 = time.time()
    base_rows = []
    invalid = 0
    empty_dirs = []
    found = {d: 0 for d in dirs}
    inputs = []

    for subject in config.SUBJECTS:
        prefix = config.PREFIX[subject]
        for d in dirs:
            path = os.path.join(d, f"{prefix}.jsonl")
            if not os.path.isfile(path):
                continue
            inputs.append(path)
            found[d] += 1
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        r = json.loads(line)
                    except json.JSONDecodeError:
                        invalid += 1
                        continue
                    r = schema.from_record(r)      # 兼容模板格式的学科文件
                    if not _valid_record(r):
                        invalid += 1
                        continue
                    base_rows.append(r)

    for d, n in found.items():
        if n == 0:
            empty_dirs.append(d)

    print(f"合并 {len(inputs)} 个学科文件 → 原卷 {len(base_rows):,} 题"
          f"（无效 {invalid:,}）")
    for d in empty_dirs:
        print(f"  ⚠️  {d} 里没有任何 physics/chemistry/biology.jsonl，已跳过")
    for s in config.SUBJECTS:
        if not any(r.get("subject") == s for r in base_rows):
            print(f"  ⚠️  没有 {s} 的原卷数据")

    by_open = {}
    ostats = None
    if with_open:
        open_items, ostats = import_open.load_open(open_src, subject=None)
        by_open = _open_by_subject(open_items)
        print(f"  爬取题库：可用 {len(open_items):,} 题，按学科并入")
    else:
        print("  爬取题库：已跳过（--no-open）")

    records, per, dups, open_added = _assemble(base_rows, by_open)
    base_total = len(records) - open_added

    print(f"去重 {dups:,} 题；最终 {len(records):,} 题"
          f"（原卷 {base_total:,} + 爬取题库 {open_added:,}）")

    if not records:
        print("没有可合并的数据")
        return 2

    output = schema.export(records, dataset_dir) if not dry_run else {
        "total": len(records),
        "per_subject": {s: per[s] for s in config.SUBJECTS if per[s]},
    }

    if not dry_run:
        answers = collections.Counter(r["answer"] for r in records)
        lines = [
            "# 合并报告", "",
            f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"- 输入目录：{'、'.join(f'`{d}`' for d in dirs)}",
            f"- 输入文件：{len(inputs)} 个",
            f"- 原卷部分：{base_total:,} 题",
            f"- 爬取题库部分：{open_added:,} 题"
            + ("（已跳过）" if not with_open else ""),
            f"- 重复（已丢弃）：{dups:,}",
            f"- 无效记录（已丢弃）：{invalid:,}",
            f"- 最终入库：**{output['total']:,}** 题",
            "", "## 学科", "", "| 学科 | 题数 |", "|---|---:|",
        ]
        for s in config.SUBJECTS:
            lines.append(f"| {s} | {output['per_subject'].get(s, 0):,} |")
        if not with_open:
            lines += ["", "> 本次只合并了原卷部分。补爬取题库请运行：",
                      "> `python 4_open.py`"]
        lines += ["", "## 答案分布", "", "| 答案 | 数量 | 占比 |", "|---|---:|---:|"]
        for a in "ABCD":
            n = answers.get(a, 0)
            lines.append(f"| {a} | {n:,} | {n / max(1, len(records)):.1%} |")
        if empty_dirs:
            lines += ["", "## 空目录（已跳过）", ""]
            lines += [f"- `{d}`" for d in empty_dirs]
        lines += ["", f"- 耗时：{time.time() - t0:.1f} 秒"]
        with open(os.path.join(dataset_dir, "merge_report.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        with open(os.path.join(dataset_dir, "merge_stats.json"), "w", encoding="utf-8") as f:
            json.dump({"inputs": inputs, "per_subject": dict(per), "dups": dups,
                       "invalid": invalid, "base_total": base_total,
                       "open_added": open_added, "output": output,
                       "elapsed_sec": round(time.time() - t0, 1)},
                      f, ensure_ascii=False, indent=2)
        print(f"报告：{os.path.join(dataset_dir, 'merge_report.md')}")

    print(f"完成：{output['total']:,} 题（"
          + " / ".join(f"{k} {v:,}" for k, v in output["per_subject"].items())
          + f"），用时 {time.time() - t0:.0f}s")
    if not with_open:
        print("当前只含原卷部分；补爬取题库：python 4_open.py")
    return 0


def open_only_run(dataset_dir: str, open_src, dry_run: bool = False) -> int:
    """在已有原卷数据集上补爬取题库（幂等：重复运行不会重复计数）。"""
    t0 = time.time()
    base_path = os.path.join(dataset_dir, "science_bench.jsonl")
    if not os.path.isfile(base_path):
        print(f"找不到 {base_path}，请先运行 --merge 或完整流程")
        return 2

    base_rows = [r for r in map(schema.from_record, _read_jsonl(base_path))
                 if _valid_record(r)]
    open_items, ostats = import_open.load_open(open_src, subject=None)
    by_open = _open_by_subject(open_items)
    records, per, dups, open_added = _assemble(base_rows, by_open)
    base_total = len(records) - open_added

    print(f"原卷 {base_total:,} 题 + 爬取题库可用 {len(open_items):,} 题 "
          f"→ 新增 {open_added:,}，最终 {len(records):,} 题（去重 {dups:,}）")

    output = schema.export(records, dataset_dir) if not dry_run else {
        "total": len(records),
        "per_subject": {s: per[s] for s in config.SUBJECTS if per[s]},
    }

    if not dry_run:
        lines = [
            "# 爬取题库补入报告", "",
            f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"- 数据集：`{base_path}`",
            f"- 原卷部分：{base_total:,} 题",
            f"- 爬取题库可用：{len(open_items):,} 题",
            f"- 本次新增：{open_added:,} 题",
            f"- 重复（已丢弃）：{dups:,}",
            f"- 最终入库：**{output['total']:,}** 题",
            "", "## 学科", "", "| 学科 | 题数 |", "|---|---:|",
        ]
        for s in config.SUBJECTS:
            lines.append(f"| {s} | {output['per_subject'].get(s, 0):,} |")
        lines += ["", "## 爬取题库过滤", "", "| 阶段 | 数量 |", "|---|---:|",
                  f"| 总题数 | {ostats.get('total', 0):,} |",
                  f"| 丢弃：多选 | {ostats.get('skip_multi_choice', 0):,} |",
                  f"| 丢弃：含图 | {ostats.get('skip_image', 0):,} |",
                  f"| 丢弃：表格/排版损坏 | {ostats.get('skip_layout', 0):,} |",
                  f"| 丢弃：选项异常（纯字母/串题） | "
                  f"{ostats.get('skip_letter_option', 0) + ostats.get('skip_merged_option', 0):,} |",
                  f"| 丢弃：选项缺失/清洗失败 | "
                  f"{ostats.get('skip_option_shape', 0) + ostats.get('skip_empty_option', 0) + ostats.get('skip_markup', 0) + ostats.get('skip_truncated_stem', 0):,} |",
                  f"| 丢弃：来源不可用（mmlu） | {ostats.get('skip_source_mmlu', 0):,} |",
                  f"| 通过闸门 | {ostats.get('passed', 0):,} |"]
        by_src = collections.Counter(x["source_paper"] for x in records
                                     if x["source_paper"].startswith(OPEN_PREFIXES))
        if by_src:
            lines += ["", "## 来源构成", "", "| 来源 | 题数 |", "|---|---:|"]
            for k, v in by_src.most_common():
                lines.append(f"| {k} | {v:,} |")
        lines += ["", f"- 耗时：{time.time() - t0:.1f} 秒"]
        with open(os.path.join(dataset_dir, "open_report.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        with open(os.path.join(dataset_dir, "open_stats.json"), "w", encoding="utf-8") as f:
            json.dump({"base_total": base_total, "open_available": len(open_items),
                       "open_added": open_added, "dups": dups, "output": output,
                       "elapsed_sec": round(time.time() - t0, 1)},
                      f, ensure_ascii=False, indent=2)
        print(f"报告：{os.path.join(dataset_dir, 'open_report.md')}")

    print(f"完成：{output['total']:,} 题（"
          + " / ".join(f"{k} {v:,}" for k, v in output["per_subject"].items())
          + f"），用时 {time.time() - t0:.0f}s")
    return 0


# ---------------------------------------------------------------- 主流程

def main(argv=None) -> int:
    args = parse_args(argv)
    t0 = time.time()

    if args.merge:
        if args.subject or args.prepare_only or args.open_only:
            print("--merge 不能与 --subject / --prepare-only / --open-only 同时使用")
            return 2
        if args.fresh:
            print("--merge 不要配合 --fresh（会删掉待合并的产物）")
            return 2
        dataset_dir = os.path.abspath(args.dataset_dir or config.DATASET_DIR)
        if args.dry_run:
            print("--dry-run：不写 dataset/")
        return merge_run(args.merge, dataset_dir,
                         open_src=args.open_src or config.OPEN_SOURCES,
                         with_open=not args.no_open, dry_run=args.dry_run)

    if args.open_only:
        if args.subject or args.prepare_only or args.fresh:
            print("--open-only 不能与 --subject / --prepare-only / --fresh 同时使用")
            return 2
        dataset_dir = os.path.abspath(args.dataset_dir or config.DATASET_DIR)
        if args.dry_run:
            print("--dry-run：不写 dataset/")
        return open_only_run(dataset_dir,
                             open_src=args.open_src or config.OPEN_SOURCES,
                             dry_run=args.dry_run)

    if args.fresh and args.dry_run:
        print("--fresh 与 --dry-run 不能同时使用")
        return 2

    subject = None
    if args.subject:
        subject = config.resolve_subject(args.subject)
        if not subject:
            print(f"不认识的学科：{args.subject}（可选：{'、'.join(config.SUBJECTS)}）")
            return 2
    subjects = [subject] if subject else config.SUBJECTS

    if args.fresh and subject:
        print("分工模式下不要用 --fresh（会删掉所有人的 corpus_clean）")
        return 2

    clean_dir = os.path.abspath(args.clean_dir or config.CLEAN_DIR)
    dataset_dir = os.path.abspath(args.dataset_dir or config.DATASET_DIR)
    raw_root = os.path.abspath(args.raw_root or config.PAPER_ROOT)
    open_src = args.open_src or config.OPEN_SOURCES
    workers = max(1, args.workers)

    if args.fresh:
        print(f"清空产物：{clean_dir} / {dataset_dir}")
        _rmdir(clean_dir)
        _rmdir(dataset_dir)

    print(f"题库：{raw_root}")
    if args.prepare_only:
        print(f"产物：{clean_dir}")
    else:
        print(f"产物：{clean_dir} → {dataset_dir}")
    if subject:
        print(f"学科：{subject}")
    print()

    index_count = None
    pstats = None
    if args.skip_prepare:
        print("[1/3] 整理材料   跳过（--skip-prepare）")
    else:
        t = time.time()
        rebuild = args.rebuild_index or (
            args.raw_root is not None
            and os.path.abspath(args.raw_root) != os.path.abspath(config.PAPER_ROOT))
        rows = corpus.build_index(force=rebuild, root=raw_root)
        index_count = len(rows)
        pstats = prepare.run(limit=args.limit, workers=workers, out_dir=clean_dir,
                             rows=rows, subjects=subjects)
        st = pstats["status"]
        print(f"[1/3] 整理材料   索引 {index_count:,} 份 → 新合并 {st.get('ok', 0):,} / "
              f"跳过 {st.get('kept', 0):,} / 缺答案 {st.get('no_answer', 0):,} / "
              f"失败 {st.get('merge_failed', 0):,}"
              + (f" / 异常 {st['error']:,}" if st.get("error") else "")
              + f"（{time.time() - t:.0f}s）")

    if args.prepare_only:
        answered, missing = corpus_state(clean_dir)
        print(f"\ncorpus_clean 就绪：有答案 {answered:,} 场 / 缺答案 {missing:,} 场")
        print(f"路径：{clean_dir}")
        return 0

    t = time.time()
    items, estats = extract.run(limit=args.limit, workers=workers,
                                clean_dir=clean_dir, subject=subject)
    parsed = sum(v["parsed"] for v in estats["per_subject"].values())
    passed = sum(v["passed"] for v in estats["per_subject"].values())
    print(f"[2/3] 提取题目   解析 {parsed:,} → 闸门 {passed:,} → 去重 {len(items):,}"
          f"（{time.time() - t:.0f}s）")

    ostats = None
    final = items
    dups_total = estats["dups"]
    if args.no_open:
        print("[3/3] 开放题库   跳过（--no-open）")
    elif not config.INCLUDE_OPEN:
        print("[3/3] 开放题库   未启用（数据集只收原卷）")
    else:
        t = time.time()
        open_items, ostats = import_open.load_open(open_src, include_blocked=False, subject=subject)
        merged = import_open.merge(items, open_items)
        final, open_dups = schema.deduplicate(merged)
        dups_total += len(open_dups)
        final = schema.sort_for_output(final)
        print(f"[3/3] 开放题库   +{len(open_items):,} → 最终 {len(final):,}"
              f"（{time.time() - t:.0f}s）")

    if args.dry_run:
        output = {
            "total": len(final),
            "per_subject": {s: sum(1 for x in final if x["subject"] == s) for s in subjects},
        }
    elif subject:
        output = schema.export_subject(final, dataset_dir, subject)
    else:
        output = schema.export(final, dataset_dir)

    if args.dry_run:
        print("\n--dry-run：未写入 dataset/")
    else:
        path = write_report(dataset_dir, raw_root=raw_root, clean_dir=clean_dir, output=output,
                            index_count=index_count, pstats=pstats, estats=estats,
                            ostats=ostats, final=final, base_total=len(items),
                            dups_total=dups_total, elapsed=time.time() - t0, args=args,
                            subjects=subjects)
        stats = {
            "elapsed_sec": round(time.time() - t0, 1),
            "index_files": index_count,
            "subject": subject,
            "prepare": pstats,
            "extract": estats,
            "open": dict(ostats) if ostats else None,
            "output": output,
        }
        with open(os.path.join(dataset_dir, "pipeline_stats.json"), "w", encoding="utf-8") as f:
            json.dump(stats, f, ensure_ascii=False, indent=2)
        print(f"\n报告：{path}")

    print(f"完成：{output['total']:,} 题（"
          + " / ".join(f"{k} {v:,}" for k, v in output["per_subject"].items())
          + f"），用时 {time.time() - t0:.0f}s")
    return 0
