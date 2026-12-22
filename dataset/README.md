# 文字题库评测数据集（train / dev / test）

本轮评测的统一题库：**21,000 道题**，8 个学科（初中 + 高中）、3 种题型，按 train / dev / test 划分。字段与评分口径遵循课程组《文字题库模型评测要求》。

## 文件

| 文件 | 题数 | 大小 | 用途 |
|---|---:|---:|---|
| `train.json` | 10,000 | 7.8 MB | 训练 / 微调 |
| `dev.json` | 1,000 | 0.76 MB | 调试提示词、输出格式与评分逻辑 |
| `test.json` | 10,000 | 7.8 MB | 正式评测（冻结配置后运行） |

- 格式：UTF-8 的 **JSON 数组**（`[{...}, {...}]`，2 空格缩进、无 BOM、LF 换行）。
- 测试集的标准答案只供评分使用，**不得输入模型，也不得用于调参**。

## 字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | `t_` + 24 位十六进制；split 内唯一、跨 split 也不重复；评分主键 |
| `school_stage` | string | `高中` / `初中` |
| `grade` | integer / null | 7–12；无法确定时 `null`（约占一半） |
| `subject` | string | `数学` `历史` `英语` `生物` `化学` `道德与法治` `物理` `地理` |
| `question_type` | string | `single_choice` 单选 / `multiple_choice` 多选 / `fill_blank` 填空 |
| `question` | string | 题干，可能含 LaTeX（如 `$\frac { 2 } { 5 }$`）与 Unicode 公式 |
| `choices` | object | 选项键 → 内容，常见 A–D，也有 A–E、A–C；填空题是 `{}` |
| `answers` | array[string] | 选择题为正确选项键（单选 1 个、多选多个）；填空题为可接受答案文本，多候选按「或」处理 |
| `answer_text` | array[string] | 与 `answers` 等长的文本：选择题为所选选项的内容，填空题为答案文本 |

## 样例

单选：

```json
{
  "id": "t_8488db1d4faa81861a4fadfc",
  "school_stage": "初中",
  "grade": 9,
  "subject": "化学",
  "question_type": "single_choice",
  "question": "下列说法正确的是",
  "choices": {
    "A": "血红蛋白在呼吸过程中起载体作用",
    "B": "油脂是供能物质，应大量摄入",
    "C": "缺乏维生素C会引起夜盲症",
    "D": "缺锌会引起贫血"
  },
  "answers": ["A"],
  "answer_text": ["血红蛋白在呼吸过程中起载体作用"]
}
```

多选：

```json
{
  "id": "t_fca9ec08f6df5dda3ee27471",
  "school_stage": "高中",
  "grade": 10,
  "subject": "数学",
  "question_type": "multiple_choice",
  "question": "已知 (eˣ -y) (x-2y) ≤0，则（ ）",
  "choices": {
    "A": "∃ x,y， 使得 x+y=0",
    "B": "∃ x,y， 使得 y=lnx",
    "C": "∀ x,y， 都有 y+x² -x≥0",
    "D": "x² +y² -2x 有最小值"
  },
  "answers": ["A", "D"],
  "answer_text": ["∃ x,y， 使得 x+y=0", "x² +y² -2x 有最小值"]
}
```

填空：

```json
{
  "id": "t_2a8cfe8fbeba678b0b2f04f2",
  "school_stage": "初中",
  "grade": 9,
  "subject": "数学",
  "question_type": "fill_blank",
  "question": "分解因式：x²-9 = ______．",
  "choices": {},
  "answers": ["(x+3)(x-3)"],
  "answer_text": ["(x+3)(x-3)"]
}
```

## 分布

**学科 × split**

| 学科 | train | dev | test | 合计 |
|---|---:|---:|---:|---:|
| 数学 | 3,092 | 310 | 3,092 | 6,494 |
| 历史 | 2,204 | 221 | 2,204 | 4,629 |
| 化学 | 1,485 | 148 | 1,486 | 3,119 |
| 生物 | 1,094 | 109 | 1,093 | 2,296 |
| 英语 | 838 | 84 | 837 | 1,759 |
| 物理 | 595 | 59 | 595 | 1,249 |
| 道德与法治 | 488 | 49 | 488 | 1,025 |
| 地理 | 204 | 20 | 205 | 429 |
| **合计** | **10,000** | **1,000** | **10,000** | **21,000** |

**题型 × split**

| 题型 | train | dev | test | 合计 |
|---|---:|---:|---:|---:|
| `single_choice` | 9,634 | 941 | 9,587 | 20,162 |
| `multiple_choice` | 129 | 13 | 147 | 289 |
| `fill_blank` | 237 | 46 | 266 | 549 |

**学段 × split**

| 学段 | train | dev | test | 合计 |
|---|---:|---:|---:|---:|
| 高中 | 6,268 | 626 | 6,266 | 13,160 |
| 初中 | 3,732 | 374 | 3,734 | 7,840 |

其它分布（test）：

- 单选答案键：A 2,139 / B 2,566 / C 2,552 / D 2,326 / E 4 —— 盲选 B 的基线为 26.8%；
- 多选答案个数：2 个 71 题、3 个 76 题；
- 填空 `answers` 个数：1 个 257 题、2 个 9 题；
- 选项数：4 个 9,711 题、5 个 20 题、3 个 3 题（单选）；
- `grade` 为 `null` 的比例：train 56.1% / dev 49.4% / test 54.2%（按 `school_stage` 统计更稳）。

## 评分口径（摘自《文字题库模型评测要求》）

| 题型 | 主指标 | 单题判分 |
|---|---|---|
| 单选 `single_choice` | 准确率 Accuracy | 只提交一个选项，与标准选项相同得 1 分 |
| 多选 `multiple_choice` | 完全匹配率 Exact Match | 与标准答案按集合比较、顺序不限；全对 1 分，漏选或多选 0 分 |
| 填空 `fill_blank` | 规范化完全匹配率 | 首尾空白与全半角统一后比较；数学答案按公布的等价表达式/数值容差/单位规则；多空按空位顺序，全对 1 分 |

- **主成绩 = 三题型宏平均**（单选准确率、多选完全匹配率、填空规范化完全匹配率各占 1/3）。
- 每个模型每轮交一个 `Predictions_<模型标识>_<轮次标识>.json`，包含本轮配置、`summary` 与逐题 `predictions`；
- **所有应测题都必须按原题 `id` 提交一条记录**，包括漏答和未尝试的题；`prediction` 用数组（无有效输出填 `null`）、`score` 为 `1/0/null`、`loss_reason` 为 `incorrect`（或多选的 `missing_options` / `extra_options` / `missing_and_extra_options`）或异常原因（`missing_prediction` / `not_attempted` / `request_failed` / `parse_error` / `invalid_format`）；
- `summary` 需含各题型的应测数、已尝试数、有效作答数、正确数、答错数、异常数、得分率，以及宏平均、总体准确率、有效覆盖率、异常率、分学段分学科统计；比率用 0–1 小数。

## 校验结果

- 三个 split 共 21,000 条：`id` 全部符合 `t_` + 24 位十六进制且唯一；split 之间**无 `id` 重叠、无内容重复**，split 内部也无重复；
- 单选：`answers` 恰 1 个且属于 `choices`，`answer_text` 与对应选项文本一致（0 例外）；
- 多选：答案均属于 `choices`、无重复、且至少 2 个；
- 填空：`choices` 为空、`answers` 非空，`answers` 与 `answer_text` 等长；
- 无空题干、无空答案。

## 注意事项

1. **`test.json` 含标准答案**（`answers` / `answer_text`）。如果要对外发布盲测版，按《文字题库模型评测要求》应删掉这两个字段，并把评分答案单独保管。
2. `grade` 约一半为 `null`；统计时建议使用 `school_stage` 或 `subject`。
3. 本目录原先是上一轮的 4,149 道高中物化生单选题；现已替换为本轮题库，旧文件仍可在 git 历史（commit `aadfd78`）中找回。
4. 仓库里的 `build/`（数据构建流水线）与 `eval/`（评测脚本）仍对应上一轮的 4,149 题格式，**尚未适配本数据集**。

## 数据来源与许可

本轮题库由课程组统一发放（题目来自公开题库与历年考试）。仅用于教学与研究，请勿商用或二次分发。
