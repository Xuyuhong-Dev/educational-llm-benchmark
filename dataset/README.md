# 数据集说明

高中物理 / 化学 / 生物单选题，**4,149 道**。每行一个 JSON 对象（JSONL，UTF-8）

| 文件 | 内容 | 条数 | 大小 |
|---|---|---:|---:|
| `physics.jsonl` | 高中物理 | 543 | 497 KB |
| `chemistry.jsonl` | 高中化学 | 2,109 | 1.7 MB |
| `biology.jsonl` | 高中生物 | 1,497 | 1.9 MB |
| `question.template.json` | 空白单题模板（同收集模板） | — | 0.2 KB |

## 字段

| 字段 | 类型 | 本数据集的取值 |
|---|---|---|
| `question_type` | string | 统一为 `single_choice` |
| `question` | string | 题干（不含选项），保留原文排版 |
| `img_url` | null | 统一为 `null`——图题已剔除 |
| `choices` | object | 固定 `{"A":…,"B":…,"C":…,"D":…}`，四项均非空 |
| `answers` | array[string] | 恰有一个元素，取值 `A`–`D` |
| `grade` | integer / null | 高中 10–12；能从试卷名认出年级时填写，认不出为 `null` |
| `subject` | string | `物理` / `化学` / `生物`（按模板要求用短名） |
| `source` | string | 试卷名；新构建的数据会带原题号，如 `…期中物理试卷 第5题` |
| `source_url` | null | 抓取来源没有可回溯的公开链接，统一为 `null` |
| `meta_data` | object | 见下表 |

`meta_data` 中的约定字段：

| 键 | 说明 |
|---|---|
| `uid` | 全局唯一键，`高中物理-123` 形式，与文件内行号一致，评测主键 |
| `group_name` | 固定 `高中物化生组` |
| `source_paper` | 考试名；开放题库题为 `百度题库 高中物理` / `Cooco 高中化学` |
| `source_file` | 原卷相对路径（`月份\考试名\文件.docx`），或开放题库原始文件 |
| `question_len` | 题干字符数 |
| `year` | 试卷年份（能从路径 `YYYY年MM月试卷` 或试卷名学年区间解析时给），否则不存在该键 |

## 样例

```json
{
  "question_type": "single_choice",
  "question": "关于分子动理论，下列说法正确的是",
  "img_url": null,
  "choices": {
    "A": "布朗运动说明固体小颗粒中的分子在永不停息地做无规则的运动",
    "B": "分子间同时存在引力和斥力，当分子间距r > r0时，分子力表现为引力",
    "C": "当分子间距r = r0时，分子力F为零，分子势能也为零",
    "D": "0℃的冰变为0℃的水，其内能不变"
  },
  "answers": ["B"],
  "grade": 11,
  "subject": "物理",
  "source": "安宁河联盟20232024学年度下期高2022级期末联考物理试题",
  "source_url": null,
  "meta_data": {
    "uid": "高中物理-1",
    "group_name": "高中物化生组",
    "source_paper": "安宁河联盟20232024学年度下期高2022级期末联考物理试题",
    "source_file": "2024年06月试卷\\【240621】四川省安宁河联盟2023-2024学年高二下学期期末联考\\…\\安宁河联盟 2023-2024 学年度下期高 2022 级期末联考物理试题.docx",
    "question_len": 16,
    "year": 2024
  }
}
```

## 读取

```python
import json

items = [json.loads(line) for line in open("dataset/physics.jsonl", encoding="utf-8")]

# 只要自建原卷题（排除百度题库 / Cooco）
paper_only = [x for x in items
              if not x["meta_data"]["source_paper"].startswith(("百度题库", "Cooco"))]

# 拼 prompt
def to_prompt(x):
    body = "\n".join(f"{k}. {v}" for k, v in x["choices"].items())
    return f"{x['question']}\n{body}"

gold = items[0]["answers"][0]        # 单选：只有一个正确选项
```

pandas 读 JSONL 时 `choices` 仍以字典保留：

```python
import pandas as pd
df = pd.concat([pd.read_json(f"dataset/{s}.jsonl", lines=True)
                for s in ("physics", "chemistry", "biology")], ignore_index=True)
df["answer"] = df["answers"].str[0]
```

需要 JSON 数组（`[ {...}, {...} ]`）时：

```python
import json
rows = [json.loads(l) for l in open("dataset/physics.jsonl", encoding="utf-8") if l.strip()]
json.dump(rows, open("physics.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
```

## 统计

| 学科 | 题数 | 原卷 | 百度题库 / Cooco | 平均题干长度 |
|---|---:|---:|---:|---:|
| 物理 | 543 | 164 | 379 | 63.7 字 |
| 化学 | 2,109 | 369 | 1,740 | 46.4 字 |
| 生物 | 1,497 | 1,497 | 0 | 82.7 字 |
| **合计** | **4,149** | **2,030** | **2,119** | **61.8 字** |

答案分布：A 795 / B 1,077 / C 1,176 / D 1,101，**盲目选 C 的基线为 28.3%**。

年级分布（`grade`）：高三 1,604、高二 295、无法识别 2,250。

年份（`meta_data.year`）：2024 年 1,084、2025 年 711、2026 年 235，其余 2,119 条为开放题库（无年份）。

## 校验结果

- 4,149 条全部通过模板校验：10 个字段齐全且顺序一致，`answers` 恰一个元素且属于 `choices`，`choices` 四项非空，`question`/`subject`/`source` 非空。
- `uid` 4,149 个互不相同；按「题干 + 四项选项」比对无重复题。
- 文件为 UTF-8、LF 换行，无 BOM。

## 引用与许可

题目原文的版权归原命题单位与来源平台所有，本仓库仅用于教学与研究目的。公开发布或商用前请自行确认许可，并保留 `source` / `meta_data.source_paper` 的来源标注。
