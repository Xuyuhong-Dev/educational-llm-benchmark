# Educational LLM Benchmark · 文字题库多学科评测

> 面向大模型的**文字题库评测基准**：**21,000 道题**，覆盖 8 个学科（初中 + 高中）、单选题 / 多选题 / 填空题三种题型，按 `train` / `dev` / `test` 划分，统一评分口径，用于比较不同模型在文字类题目上的能力。

<p align="left">
  <img alt="questions" src="https://img.shields.io/badge/questions-21%2C000-blue">
  <img alt="subjects" src="https://img.shields.io/badge/subjects-8-brightgreen">
  <img alt="types" src="https://img.shields.io/badge/question_types-3-orange">
  <img alt="splits" src="https://img.shields.io/badge/splits-train%20%2F%20dev%20%2F%20test-9cf">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-green">
</p>

仓库当前发布的是本轮《文字题库模型评测要求》对应的题库与数据卡片（`dataset/`）。上一轮的 4,149 道高中物化生单选题与构建流水线（`build/`）、评测脚本（`eval/`）仍保留在仓库中，但与本轮数据格式不同，**尚未适配**，详见[上一轮内容](#上一轮内容保留)。

---

## 目录

- [数据集速览](#数据集速览)
- [快速开始](#快速开始)
- [评分口径与评测协议](#评分口径与评测协议)
- [提交格式](#提交格式)
- [仓库结构](#仓库结构)
- [上一轮内容（保留）](#上一轮内容保留)
- [数据来源与许可](#数据来源与许可)
- [说明与已知限制](#说明与已知限制)
- [English Abstract](#english-abstract)

---

## 数据集速览

| 文件 | 题数 | 大小 | 用途 |
|---|---:|---:|---|
| `dataset/train.json` | 10,000 | 7.8 MB | 训练 / 微调 |
| `dataset/dev.json` | 1,000 | 0.76 MB | 调试提示词、输出格式与评分逻辑 |
| `dataset/test.json` | 10,000 | 7.8 MB | 正式评测（冻结配置后运行） |

- **覆盖**：8 个学科——数学、历史、英语、生物、化学、道德与法治、物理、地理；学段为初中、高中；题型为单选、多选、填空。
- **格式**：UTF-8 的 JSON 数组，每条记录 9 个字段：`id` / `school_stage` / `grade` / `subject` / `question_type` / `question` / `choices` / `answers` / `answer_text`。
- **测试集题型**：单选 9,587、多选 147、填空 266。
- **数据质量**：21,000 条 `id` 全唯一；train / dev / test 之间无 `id` 重叠、无内容重复；单选答案与选项文本一致；无空题干、无空答案。
- **基线**：单选盲选 B 的准确率为 26.8%，多选/填空需用对应口径评估。

字段、样例与完整分布见 [`dataset/README.md`](dataset/README.md)。

---

## 快速开始

读取数据（Python）：

```python
import json

rows = json.load(open("dataset/dev.json", encoding="utf-8"))
x = rows[0]

print(x["id"], x["subject"], x["question_type"])
print(x["question"])
print(x["choices"])       # 填空题为 {}
print(x["answers"])       # 单选 ["B"]；多选 ["A", "D"]；填空 ["(x+3)(x-3)"]
```

评测流程（按《文字题库模型评测要求》）：

1. 用 `train.json` 训练 / 微调（需要训练时）；
2. 用 `dev.json` 调试提示词、输出格式与评分逻辑；
3. **冻结**模型和提示词配置，在 `test.json` 上运行评测；
4. 用评分程序按题型规则逐题判分，为每个模型、每一轮输出一份 `Predictions_<模型标识>_<轮次标识>.json`；
5. 提交逐题记录与 `summary` 汇总（题型宏平均、总体准确率、有效覆盖率、异常率、分学段/分学科统计）。

> ⚠️ 仓库里的 [`eval/evaluate.py`](eval/evaluate.py) 与 [`build/`](build) 是上一轮的脚本，**只支持上一版 4,149 题格式**；本轮数据的运行与评分脚本尚未加入本仓库。

---

## 评分口径与评测协议

| 题型 | 主指标 | 单题判分 |
|---|---|---|
| 单选 `single_choice` | 准确率 Accuracy | 只提交一个选项；与标准选项相同得 1 分 |
| 多选 `multiple_choice` | 完全匹配率 Exact Match | 与标准答案按集合比较、顺序不限；全对 1 分，漏选或多选 0 分 |
| 填空 `fill_blank` | 规范化完全匹配率 | 统一处理首尾空白与全半角差异后比较；数学答案按公布的等价表达式、数值容差与单位规则；多空按空位顺序，全对 1 分 |

- **主成绩 = 三题型宏平均**：单选准确率、多选完全匹配率、填空规范化完全匹配率各占 1/3，避免单选占比过高掩盖其它题型。
- **总体准确率** = 正确总数 ÷ 有效作答总数。
- **有效覆盖率** = 有效作答数 ÷ 应测题数；**异常率** = 异常题数 ÷ 应测题数。
- **异常分类**：`missing_prediction`（漏答）、`not_attempted`（未尝试）、`request_failed`（请求失败）、`parse_error`（无法解析）、`invalid_format`（格式不合规）；每题只计一种最终状态，重试后成功按成功答卷计分。
- 某题型没有有效作答时，该题型得分率与该轮宏平均填 `null`。
- 汇总还需给出**按学段、按学科**的正确数、有效作答数与准确率；跨模型比较应使用各方共同有效的题目计算可比得分，并注明共同样本量与缺失数。
- 测试集标准答案只供评分使用，**不得输入模型，也不得用于调参**。
- 若使用 mT5 微调数据，统一评测范围为实际可用的 **9,996 个 test ID**（见《文字题库模型评测要求》）。

---

## 提交格式

同一模型的不同提示词、参数、随机种子或重复测试，使用不同的 `run_id`，每轮各交一份 UTF-8 JSON（下列数字仅为格式示意）：

```json
{
  "model_id": "example-model",
  "model_version": "v1",
  "run_id": "run-01",
  "split": "test",
  "config": {"prompt_version": "v1", "decoding": "greedy"},
  "summary": {
    "expected": 10000,
    "attempted": 10000,
    "valid": 9990,
    "correct": 7000,
    "incorrect": 2990,
    "anomalies": 10,
    "coverage": 0.999,
    "anomaly_rate": 0.001,
    "accuracy": 0.7007,
    "macro_by_type": 0.68,
    "by_type": {"single_choice": {"...": "..."}},
    "anomaly_by_reason": {"parse_error": 6, "request_failed": 4}
  },
  "predictions": [
    {"id": "t_5bdb3a7cc2fafd049c207c0c", "prediction": ["D"], "score": 0, "loss_reason": "incorrect"}
  ]
}
```

- **所有应测题都必须按原题 `id` 提交一条记录**，包括漏答和未尝试的题；`prediction` 用数组（无有效输出填 `null`），`score` 取 `1 / 0 / null`。
- `loss_reason`：得 1 分填 `null`；有效但答错填 `incorrect`（多选可细分 `missing_options` / `extra_options` / `missing_and_extra_options`）；异常填对应异常原因。
- 比率字段用 0–1 的小数；`summary` 需另含分学段、分学科统计。

---

## 仓库结构

```text
.
├── dataset/                   # 本轮评测题库
│   ├── train.json             # 10,000 题
│   ├── dev.json               # 1,000 题
│   ├── test.json              # 10,000 题
│   └── README.md              # 字段、样例、分布、评分口径摘要
├── build/                     # [上一轮] 数据集构建流水线（4,149 题版本）
├── eval/                      # [上一轮] 评测脚本（4,149 题版本）
│   ├── evaluate.py
│   └── README.md
├── docs/
│   └── PIPELINE.md            # [上一轮] 分工执行手册
├── requirements.txt
├── LICENSE
└── PUBLISH.md                 # 推送到 GitHub 的操作步骤（发布后可删除）
```

---

## 上一轮内容（保留）

仓库历史中保留着上一轮（2026 年 11 月）的完整版本：

- **数据集**：4,149 道高中物理 / 化学 / 生物单选题（原卷 2,030 + 开放题库 2,119），字段对齐当时的《题目数据集 JSON 收集模板》；
- **构建流水线**（`build/`）：从 2,000+ 份真题 docx 整理语料 → 提取题目 → 质量闸门 → 去重导出；
- **评测脚本**（`eval/`）：900 题抽样、7 款模型对比、分学科准确率与耗时统计；
- 旧的 README 与数据见 [commit `aadfd78`](https://github.com/Xuyuhong-Dev/educational-llm-benchmark/tree/aadfd78)。

这些内容与本轮题库无关，保留是为了记录项目演进过程；**本轮评测请以 `dataset/` 下的三个 JSON 为准**。

---

## 数据来源与许可

- 本轮题库由课程组统一发放，题目来自公开题库与历年考试，**仅用于教学与研究**，请勿商用或二次分发。
- 代码部分以 [MIT](LICENSE) 发布。

---

## 说明与已知限制

1. **`test.json` 含标准答案**（`answers` / `answer_text`）。若要对外分发盲测版，应按要求删掉这两个字段，评分答案单独保管。
2. **`grade` 约一半为 `null`**（原题库未标年级），统计时建议用 `school_stage` 或 `subject`。
3. **分布不均衡**：数学 6,494 题最多、地理 429 题最少；高中 13,160 题、初中 7,840 题；测试集中多选仅 147 题、填空仅 266 题，因此主成绩采用题型宏平均。
4. **本轮尚无评分脚本**：`eval/` 与 `build/` 仍是上一轮 4,149 题格式的代码，运行前需要按本轮字段适配。
5. 选项数不固定：单选多为 A–D，也存在 A–E 和 A–C 的题（test 中 20 题与 3 题），判分时按 `choices` 实际键处理。

---

## English Abstract

**Educational LLM Benchmark (Text Question Bank)** — a 21,000-question Chinese benchmark covering 8 subjects across junior- and senior-high school, with three question types (single choice, multiple choice, fill in the blank), released as train (10,000) / dev (1,000) / test (10,000) splits. Every record carries a stable `id`, `school_stage`, `grade`, `subject`, `question_type`, `question`, `choices`, `answers` and `answer_text`. The main score is the macro average of per-type accuracy (single choice), exact match (multiple choice) and normalized exact match (fill in the blank), with coverage and anomaly-rate reporting. Splits are disjoint by `id` and by content; the test set contains 9,587 single-choice, 147 multiple-choice and 266 fill-in-the-blank items.
