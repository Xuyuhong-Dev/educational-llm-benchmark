# Educational LLM Benchmark · 高中物化生

> 面向大模型的**高中物理 / 化学 / 生物单选题**评测基准：**4,149 道**四选一题目，全部自带答案，图片题已尽量剔除，纯文本即可作答。

<p align="left">
  <img alt="questions" src="https://img.shields.io/badge/questions-4%2C149-blue">
  <img alt="subjects" src="https://img.shields.io/badge/subjects-3-brightgreen">
  <img alt="answers" src="https://img.shields.io/badge/answers-100%25%20from%20exam%20keys-orange">
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-3776ab">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-green">
</p>

本仓库包含三部分：**数据集**（`dataset/`）、**从原始试卷重建数据集的流水线**（`build/`）、**模型评测脚本**（`eval/`）。数据全部由规则流水线从真题 docx 与开放题库中抽取，**不调用任何模型生成答案**。数据字段严格对齐课程下发的 **《题目数据集 JSON 收集模板》**（10 个字段），详见 [`dataset/README.md`](dataset/README.md)。

---

## 目录

- [数据集速览](#数据集速览)
- [快速开始](#快速开始)
- [评测协议](#评测协议)
- [评测结果](#评测结果)
- [数据处理流水线](#数据处理流水线)
- [仓库结构](#仓库结构)
- [数据来源与合规](#数据来源与合规)
- [已知限制](#已知限制)
- [团队分工](#团队分工)
- [致谢](#致谢)

---

## 数据集速览

| 学科 | 题数 | 原卷 | 百度题库 / Cooco | 平均题干长度 |
|---|---:|---:|---:|---:|
| 高中物理 | 543 | 164 | 379 | 63.7 字 |
| 高中化学 | 2,109 | 369 | 1,740 | 46.4 字 |
| 高中生物 | 1,497 | 1,497 | 0 | 82.7 字 |
| **合计** | **4,149** | **2,030** | **2,119** | — |

- **字段**：对齐《题目数据集 JSON 收集模板》的 10 个字段——`question_type` / `question` / `img_url` / `choices` / `answers` / `grade` / `subject` / `source` / `source_url` / `meta_data`。
- **题型**：单选题（A/B/C/D 唯一答案），无多选题、无填空题。
- **答案**：全部自带，取自原卷答案表 / 答案文件 / 解析版，不做模型猜测。
- **去重**：按「题干 + 四个选项」归一化后全局去重，当前数据 0 重复。
- **答案分布**：A 19.2% / B 26.0% / C 28.4% / D 26.5%，盲目选 C 的基线为 28.3%。
- **图片题**：已按「图片对象 + 关键词」剔除，仍有 **16 道（0.39%）** 残留，见[已知限制](#已知限制)。

字段与样例见 [`dataset/README.md`](dataset/README.md)。

---

## 快速开始

### 1. 直接评测现成数据集

```bash
pip install -r requirements.txt

export DASHSCOPE_API_KEY=<your-key>          # Windows: $env:DASHSCOPE_API_KEY = "<your-key>"
export OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1

python eval/evaluate.py
```

默认每学科随机抽 300 题（固定种子 42，共 900 题），逐个模型评测，结果写入 `eval_results/`：
每个模型一份 `<model>.jsonl`（逐题明细，支持断点续跑）+ 一份 `midterm_summary.csv`（汇总表）。

模型列表在 `eval/evaluate.py` 的 `MODEL_CONFIGS` 中按平台实际模型 ID 修改。

### 2. 从原始试卷重建数据集

```bash
pip install -r requirements.txt          # 构建部分其实只需要 python-docx，其余是评测依赖

# 把真题 docx 放进 build/raw_papers/<月份>/...，或用 PAPER_ROOT 指定任意位置
python build/run.py                       # 全流程：整理 → 提取 → 合并 → 导出
python build/run.py --no-open             # 只用原卷，不并入开放题库
python build/run.py --limit 20 --dry-run  # 每学科只跑 20 场，只统计不写文件
```

`run.py` 会把结果写回 `dataset/`，`--help` 可看全部参数。

> 原始题库不随仓库分发（体量过大且含版权材料），仓库只发布构建后的数据集与代码。
> 想复现原卷部分，需要自备 2024–2026 高三 docx 真题包，目录结构见 [数据处理流水线](#数据处理流水线)。

---

## 评测协议

| 项目 | 设置 |
|---|---|
| 抽样 | 每学科 300 题，`RANDOM_SEED = 42` 分层随机抽样，共 900 题 |
| Prompt | Zero-shot Answer-Only，要求只输出选项字母 |
| 解码 | `temperature = 0`；可关闭思考的模型用 `extra_body={"enable_thinking": False}`，`max_tokens = 32` |
| 思考模型 | `glm-5.3` 放开 `max_tokens = 2048`；推理小模型限制 1024，防止复读死循环 |
| 答案抽取 | 正则先剔除 `<think>...</think>`，再按优先级匹配 A/B/C/D |
| 异常分类 | `TRUNCATED`（`finish_reason == "length"` 且无有效输出）、`INVALID`（格式错误）、`ERROR`（接口报错，自动重跑） |
| 指标 | 分学科准确率、总准确率、截断率、无效/报错率、平均输出 token、平均耗时 |

7 款模型面对的是**完全相同的 900 道题**，避免按顺序截取导致题目集中在同一套卷子上。

Prompt 模板：

```text
以下是中国关于{subject}考试的单项选择题，?
请选出其中的正确答案。只需输出唯一正确的选项字母（A、B、C或D），
不要输出任何解释或多余内容。

{question}
A. {A}
B. {B}
C. {C}
D. {D}
答案：
```

---

## 评测结果

7 款模型 × 900 题（每学科 300 题）：

| 模型 | 梯队 | 物理(%) | 化学(%) | 生物(%) | 总准确率(%) | 平均输出 token | 平均耗时(s) |
|---|---|---:|---:|---:|---:|---:|---:|
| qwen4-max | 闭源旗舰 | 94.33 | 93.00 | 90.33 | **92.56** | 2.0 | 1.34 |
| kimi-k3.1-pro | 闭源旗舰 | 93.67 | 94.00 | 90.00 | **92.56** | 7.2 | 1.23 |
| deepseek-v4-pro | 开源主力 | 92.33 | 90.00 | 87.33 | 89.89 | 1.0 | 0.99 |
| glm-5.3 | 开源思考 | 93.67 | 92.00 | 79.33 | 88.33 | 741.2 | 8.35 |
| deepseek-v4.1-flash | 轻量高速 | 89.00 | 85.00 | 83.00 | 85.67 | 2.0 | 0.58 |
| qwen3.8-27b | 中等开源 | 87.33 | 83.00 | 83.00 | 84.44 | 2.0 | 0.45 |
| deepseek-r1-distill-1.5b | 小参推理 | 49.67 | 34.67 | 35.00 | 39.78 | 797.2 | 22.74 |

> 以上为本项目实测结果（模型 ID 为评测当时平台上的名称）。重跑会因平台版本、限流与随机性有波动。

**主要发现**

1. **全员「物理 > 化学 > 生物」**：生物题干偏长、隐性图表与细碎概念多，零样本直答最易失分；物理经「无图」筛选后留下的是概念辨析、物理学史与定性判断，反而拉高了得分。
2. **思考链并非总是增益**：`glm-5.3` 在有长材料题上过度发散，4.44% 的题目耗尽 2048 token 被截断，生物单项跌到 79.33%。
3. **参数规模是硬门槛**：1.5B 推理模型总分 39.78%，化学/生物双双跌至 35% 左右，推理链无法弥补知识量不足。
4. **本地模型补充实验**：7B 直答 72.10% > 3B 直答 58.47%；但 3B 上 CoT（49.93%）反而**低于**直答，而 0.5B 上 CoT（29.94%）**高于**直答（23.70%）——中型模型用 CoT 易被逻辑干扰，极小模型才需要 CoT 帮忙梳理。

---

## 数据处理流水线

原始题库（2,000+ 份 docx）→ 语料 → 数据集，全部规则化、可重跑：

```text
①  整理材料   索引 docx → 按考试场次配对试卷与答案 → 合并成一份 Word
              产物：corpus_clean/<学科>/<月份>/<考试名>/{01_试卷.docx, 02_答案.docx, 03_合并.docx, meta.json}
              （找不到答案的场次进 corpus_clean/未配答案/，不进入数据集）

②  提取题目   段落顺序读取（保留 OMML 公式）→ 题号切题干 → 选项标记切 A–D
              → 按题号对齐答案（答案表横排/竖排、区间如「1–5 DDBBA」、解析版读【答案】）
              → 质量闸门 → 去重

③  合并导出   原卷三学科合并，再并入开放题库的无图单选题 → 全局去重 → 统一编号导出
```

**质量闸门**（唯一判定入口 `build/raw_build/gates.py`，拦截原因会被统计）：

| 检查 | 规则 |
|---|---|
| 选项完整性 | 缺项、占位、悬空标点、重复选项 |
| 文本完整性 | 截断、题干过短、页眉页脚等垃圾文本 |
| 公式可读性 | 连续空格（公式在转换中丢失） |
| 图文依赖 | 文档含图片对象，或题干出现「如图 / 装置图 / 晶胞 / 流程图」等关键词 |
| 题型与答案 | 多选题、没有答案的题 |

阶段漏斗（一次全量运行的统计示例；并发写入与题库增量会让重建数字略有浮动）：

| 阶段 | 数量 |
|---|---:|
| 题库索引文件（doc / docx / pdf） | 17,017 |
| 可配对答案的考试场次 | 654 |
| 缺答案场次（`未配答案/`，不处理） | 650 |
| 解析出题目 | 10,311 |
| 通过质量闸门 | 2,442 |
| 原卷入库（去重 + 编号后） | 2,030 |
| 开放题库补入 | 2,119 |
| **最终入库（本仓库发布的版本）** | **4,149** |

> 早期版本曾并入更多开放来源（C-Eval、CMMLU、GAOKAO-Bench 等），总量达到 4,935 题；当前版本按来源规则只保留百度题库与 Cooco，因此为 4,149 题。

---

## 仓库结构

```text
.
├── dataset/                   # 发布的数据集（每行一道单选题，字段对齐收集模板）
│   ├── physics.jsonl
│   ├── chemistry.jsonl
│   ├── biology.jsonl
│   ├── question.template.json # 空白单题模板（与课程模板一致）
│   └── README.md              # 字段说明与数据卡片
├── build/                     # 数据集构建流水线
│   ├── run.py                 # 单入口：整理 → 提取 → 合并 → 导出
│   ├── 1_prepare.py           # 只做第 ① 步
│   ├── 3_merge.py             # 只做三学科合并
│   ├── 4_open.py              # 只叠加开放题库（幂等）
│   └── raw_build/
│       ├── config.py          # 路径与学科常量（全部可用环境变量覆盖）
│       ├── pipeline.py        # 三步编排 + 报告
│       ├── corpus.py          # 题库索引、docx 文本抽取、试卷-答案配对
│       ├── parser.py          # 题干/选项切分、答案解析
│       ├── gates.py           # 质量闸门（唯一判定入口）
│       ├── schema.py          # 字段定义、去重、排序、导出
│       ├── quality.py         # 归一化、去重键、图片关键词
│       ├── prepare.py         # ① 整理
│       ├── extract.py         # ② 提取
│       └── import_open.py     # ③ 开放题库
├── eval/
│   ├── evaluate.py            # 模型评测（抽样、调用、解析、统计、断点续跑）
│   └── README.md              # 评测协议与输出字段
├── docs/
│   └── PIPELINE.md            # 分工执行手册与交接契约
├── requirements.txt
├── LICENSE
└── PUBLISH.md                 # 推送到 GitHub 的操作步骤（发布后可删除）
```

---

## 数据来源与合规

| 来源 | 说明 |
|---|---|
| 原卷（2,030 题） | 2024–2026 年各省市高三模考、名校联考、月考试题的 docx 文件（2,000+ 份） |
| 百度题库（1,339 题） | 物理 378 + 化学 961 |
| Cooco 可圈可点（780 题） | 物理 1 + 化学 779，<http://znzj.cooco.net.cn>（MIT 许可的 [k12-crawler](https://github.com/lingjj59/k12-crawler) 抓取） |

⚠️ **再分发提示**：原卷题目与百度题库题目的版权归原命题单位/平台所有，本项目仅用于**教学与研究**。若要公开发布或商用，请自行确认许可，并保留来源标注（`meta_data.source_paper` / `meta_data.source_file` 已记录每道题的来源）。开放题库部分建议在论文/报告中单列对照，不要与自建原卷部分混算。

---

## 已知限制

1. **只处理 docx**：题库中 42,000+ 份 PDF 多为扫描件，无 OCR 不可用。
2. **图题基本被丢弃**：既查 docx 图片对象，也查「如图 / 装置图 / 晶胞」等关键词——这会让物理的压轴题大量流失。关键词闸门仍漏掉「图示 / 据图 / 图（a）」等变体，复查后 **16 道题（0.39%）** 仍引用配图，名单见 [`dataset/README.md`](dataset/README.md#已知问题)。
3. **个别化学公式是图片**，会留下残句（如「浸入一定浓度的和溶液中」）。
4. **开放题库题的识别**：`meta_data.source_paper` 前缀为 `百度题库` / `Cooco`；`grade` 有 2,250 条为 `null`（文件名认不出年级），`source_url` 统一为 `null`。
5. **学科不均衡**：化学 50.8%、生物 36.1%、物理 13.1%；物理原卷通过闸门比例仅约 6%，现存物理题约 70% 来自开放题库。
6. **650 场原卷未配到答案**未被利用，需人工或模型补答案才能进入数据集。
7. 从零重建的题量可能与已发布的 4,149 题略有差异（并发写入与题库增量导致），已发布版本以本仓库 `dataset/` 为准。

---


## 致谢

- [k12-crawler](https://github.com/lingjj59/k12-crawler)（MIT）：百度题库 / Cooco 的站点适配与抓取，本仓库只调用其输出，不包含其源码。
- Prompt 设计参考 C-Eval / E-Eval 的 zero-shot answer-only 范式。

---

## English Abstract

**Educational LLM Benchmark (High-School Physics / Chemistry / Biology)** — a 4,149-question, 4-option, answer-bearing Chinese multiple-choice benchmark for evaluating LLMs. All answers come from the original exam keys; no LLM is used to generate labels. Questions are extracted from 2,000+ real 2024–2026 exam `.docx` files plus crawled public banks (Baidu Tiku, Cooco) by a rule-based pipeline (`build/`) with explicit quality gates: image-dependent items, truncated text, placeholders and multi-answer questions are dropped (16 figure references remain, see 已知限制). The eval harness (`eval/`) samples 300 items per subject with a fixed seed and reports per-subject accuracy, truncation rate and latency. Reference results for 7 models are in [评测结果](#评测结果).

---

## License

代码与数据集整理部分以 [MIT](LICENSE) 发布；题目原文版权归原命题单位与来源平台所有，见[数据来源与合规](#数据来源与合规)。
