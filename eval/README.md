# 模型评测

`evaluate.py` 对数据集做分层随机抽样，调用 OpenAI 兼容接口逐个模型评测，输出逐题明细与汇总表。

## 输入数据格式

脚本按《题目数据集 JSON 收集模板》读取 `dataset/*.jsonl`，用到其中 5 个字段：

| 字段 | 用途 |
|---|---|
| `question` + `choices` | 拼 prompt（按 `A.`–`D.` 顺序展开） |
| `answers` | 取第一个元素作为标准答案（单选恒为一个） |
| `subject` | `物理` / `化学` / `生物`，拼 prompt 与分学科统计时转成 `高中物理` 等全称 |
| `meta_data.uid` | 逐题主键，断点续跑按它去重 |

旧的扁平格式（`A`~`D` / `answer` / `id`）也能读，脚本会自动识别。

## 安装与运行

```bash
pip install openai tqdm pandas
```

```bash
# PowerShell
$env:DASHSCOPE_API_KEY = "<your-key>"
$env:OPENAI_BASE_URL   = "https://dashscope.aliyuncs.com/compatible-mode/v1"
python evaluate.py

# bash
export DASHSCOPE_API_KEY=<your-key>
python evaluate.py
```

脚本不会读取任何写在代码里的密钥：未设置 `DASHSCOPE_API_KEY` 时直接退出并提示。

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `DASHSCOPE_API_KEY` | 无（必填） | 接口密钥 |
| `OPENAI_BASE_URL` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 任意 OpenAI 兼容地址 |
| `DATA_DIR` | `<仓库根>/dataset` | 数据集目录（读 `physics.jsonl` 等三个文件） |
| `OUTPUT_DIR` | `<仓库根>/eval_results` | 结果输出目录 |

## 代码里的配置区

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MAX_WORKERS` | 8 | 并发线程数；频繁 429 限流时调低到 4–5 |
| `SAMPLE_PER_SUBJECT` | 300 | 每学科抽样题数（物化生共 900 题） |
| `RANDOM_SEED` | 42 | 固定种子，保证所有模型做同一套题 |
| `MODEL_CONFIGS` | 7 个模型 | 模型 ID → `{disable_thinking, max_tokens, temperature}` |

换模型时只改 `MODEL_CONFIGS` 的键（平台的模型 ID 各不相同），并按需调整 `max_tokens`：

```python
MODEL_CONFIGS = {
    "your-model-id": {"disable_thinking": True, "max_tokens": 32, "temperature": 0.0},
    "your-thinking-model": {"disable_thinking": False, "max_tokens": 2048, "temperature": 0.0},
}
```

## 评测协议

- **抽样**：每学科 300 题，`random.Random(42).sample`，三个学科合并为 900 题；所有模型面对完全相同的题目。
- **Prompt**：zero-shot answer-only，要求只输出选项字母（模板见仓库根 README）。
- **思考模式**：`disable_thinking=True` 时通过 `extra_body={"enable_thinking": False}` 关闭思考链；若平台不支持该参数，脚本自动降级（去掉 `extra_body` 并把 `max_tokens` 提到 2048）后重试。
- **重试**：单题最多 3 次，失败后标记 `ERROR`。
- **断点续跑**：结果先落盘再汇总；重跑时跳过历史成功记录，只补跑 `ERROR` 题。

## 输出

### `eval_results/<model>.jsonl`（逐题明细）

| 字段 | 说明 |
|---|---|
| `uid` | 题目的全局唯一键 |
| `subject` | 学科 |
| `gold` | 标准答案 |
| `pred` | 模型答案，或 `INVALID` / `TRUNCATED` / `ERROR` |
| `is_correct` | `1` / `0` |
| `finish_reason` | 接口返回的结束原因 |
| `raw_output` | 原始输出前 200 字符，便于排查 |
| `has_reasoning` | 是否带思考过程 |
| `completion_tokens` / `total_tokens` | token 用量 |
| `latency` | 单题耗时（秒），失败为 `-1` |

### `eval_results/midterm_summary.csv`（汇总）

`Model`、`总题数`、`高中物理`、`高中化学`、`高中生物`、`总准确率(%)`、`截断率(%)`、`无效/报错(%)`、`平均输出Token`、`平均耗时(s)`。

## 指标口径

| 指标 | 定义 |
|---|---|
| 准确率 | `is_correct` 的均值；`INVALID` / `TRUNCATED` / `ERROR` 均计为错 |
| 截断率 | `pred == "TRUNCATED"` 的占比（输出被 `max_tokens` 截断） |
| 无效/报错率 | `pred ∈ {INVALID, ERROR}` 的占比 |
| 平均耗时 | 只统计 `latency > 0` 的成功请求 |

报告结果时建议同时给出：① 全部 4,149 题的总体成绩（可选）；② 900 题抽样成绩；③ 与「盲目选 C = 28.3%」这一基线对比。
