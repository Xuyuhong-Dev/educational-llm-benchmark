# 分工执行手册

三个人以上并行做数据时，按下面的顺序执行。任何一步都不需要改代码，只跑命令。

## 流程

| 顺序 | 谁 | 命令 | 作用 | 产物 |
|---|---|---|---|---|
| 1 | 组长 | `python build/1_prepare.py` | 整理原始题库 | `build/corpus_clean/` |
| 2 | 物理组 | `python build/run.py --subject 物理 --skip-prepare --dataset-dir work/physics` | 物理原卷 | `work/physics/physics.jsonl` |
| 2 | 化学组 | `python build/run.py --subject 化学 --skip-prepare --dataset-dir work/chemistry` | 化学原卷 | `work/chemistry/chemistry.jsonl` |
| 2 | 生物组 | `python build/run.py --subject 生物 --skip-prepare --dataset-dir work/biology` | 生物原卷 | `work/biology/biology.jsonl` |
| 3 | 组长 | `python build/3_merge.py` | 合并三学科原卷 | `dataset/*` |
| 4 | 组长 | `python build/4_open.py` | 叠加开放题库（幂等） | `dataset/*` |

三组可以同时跑第 2 步；第 3 步要等三份 jsonl 都到齐；第 4 步要等第 3 步跑完。

> 第 2 步的 `--subject` 接受全称、简称或英文（`高中物理` / `物理` / `physics`）。
> 组员机器上只有语料时，把 `build/` 与 `build/corpus_clean/` 一起拷过去即可；语料可以只拷自己学科的那一份（`corpus_clean/高中物理/`），用 `CLEAN_DIR` 环境变量指到该目录。

## 交接契约

三组必须遵守以下四条，否则第 3 步合并会报警：

| 项目 | 约定 |
|---|---|
| 字段 | 由 `build/raw_build/schema.py` 的 `COLUMNS` 固定为收集模板的 10 个字段，不要增删 |
| 闸门 | 只走 `build/raw_build/gates.py` 的 `check()`，不要各自放宽 |
| 文件 | 每人只写 `<prefix>.jsonl`，不写 `science_bench.jsonl` |
| 范围 | 三组只交原卷部分，开放题库由组长在第 4 步统一补 |
| id | 组内编号是临时的，合并时统一重编（`meta_data.uid` 同步重算） |

## 自检

第 2 步跑完，组员在自己的产物上检查（产物已是收集模板格式）：

```bash
python - <<'PY'
import json, collections
rows = [json.loads(l) for l in open("work/physics/physics.jsonl", encoding="utf-8")]
print("题数", len(rows))
print("学科", collections.Counter(r["subject"] for r in rows))
print("答案", collections.Counter(r["answers"][0] for r in rows))
print("缺选项", sum(1 for r in rows if len(r["choices"]) != 4
                   or not all(v.strip() for v in r["choices"].values())))
print("答案越界", sum(1 for r in rows if r["answers"][0] not in r["choices"]))
print("字段", list(rows[0].keys()) if rows else "无数据")
PY
```

题数为 0 时先看 `build/corpus_clean/manifest.csv`：若大量场次落在 `未配答案`，说明试卷与答案没能配对，检查文件名里是否带了「答案 / 解析 / 原卷」等类型词。

## 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 第 1 步新合并 0 / 跳过 0 | `PAPER_ROOT` 没指对，或目录里没有 docx | 检查 `build/raw_build/config.py` 的默认值或设 `PAPER_ROOT` |
| 索引数量不对 | 用了旧的索引缓存 | `python build/run.py --rebuild-index`（改 `PAPER_ROOT` 后会自动重建，不必手动加） |
| 合并报「缺少这些文件」 | 某个组的第 2 步没跑完 | 补齐后再跑第 3 步 |
| 学科串了（化学题出现在物理里） | 文件名与目录名都不含学科词 | 把文件放到 `<学科>/` 目录下，或文件名带上学科 |
