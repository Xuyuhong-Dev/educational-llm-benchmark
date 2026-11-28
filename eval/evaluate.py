import json
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from openai import OpenAI, BadRequestError
from tqdm import tqdm
import pandas as pd

# ================= 1. 基础配置区 =================
# 密钥只从环境变量读取，绝不写进代码：
#   PowerShell:  $env:DASHSCOPE_API_KEY = "<your-key>"
#   bash:        export DASHSCOPE_API_KEY=<your-key>
API_KEY = os.getenv("DASHSCOPE_API_KEY", "").strip()
# 任意 OpenAI 兼容接口均可，换成你所用平台的地址
BASE_URL = os.getenv("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(_HERE)
DATA_DIR = os.getenv("DATA_DIR") or os.path.join(_REPO, "dataset")
DATA_FILES = [
    os.path.join(DATA_DIR, "biology.jsonl"),
    os.path.join(DATA_DIR, "chemistry.jsonl"),
    os.path.join(DATA_DIR, "physics.jsonl"),
]

OUTPUT_DIR = os.getenv("OUTPUT_DIR") or os.path.join(_REPO, "eval_results")

# 数据集里 subject 是「物理 / 化学 / 生物」，拼 prompt 与汇总时用全称
SUBJECT_FULL = {"物理": "高中物理", "化学": "高中化学", "生物": "高中生物"}
MAX_WORKERS = 8             # 并发线程数（若频繁触发 429 限流可调低至 4~5）
SAMPLE_PER_SUBJECT = 300    # 每个科目随机抽取 300 题（物化生共 900 题）
RANDOM_SEED = 42            # 固定随机种子，确保 7 个模型测的是完全相同的 900 题

# ================= 2. 模型差异化配置 =================
# 示例配置：把 key 换成你实际能调用的模型 ID（不同平台的模型名并不通用）
MODEL_CONFIGS = {
    "qwen4-max": {
        "disable_thinking": True,
        "max_tokens": 32,
        "temperature": 0.0,
    },
    "kimi-k3.1-pro": {
        "disable_thinking": True,
        "max_tokens": 32,
        "temperature": 0.0,
    },
    "deepseek-v4-pro": {
        "disable_thinking": True,
        "max_tokens": 32,
        "temperature": 0.0,
    },
    "glm-5.3": {
        "disable_thinking": False,  # 默认带思考，放开长度避免截断
        "max_tokens": 2048,
        "temperature": 0.0,
    },
    "qwen3.8-27b": {
        "disable_thinking": True,
        "max_tokens": 32,
        "temperature": 0.0,
    },
    "deepseek-v4.1-flash": {
        "disable_thinking": True,
        "max_tokens": 32,
        "temperature": 0.0,
    },
    "deepseek-r1-distill-qwen-1.5b": {
        "disable_thinking": False,  # 纯推理模型
        "max_tokens": 1024,         # 限制在 1024，防止小模型复读导致耗时过长
        "temperature": 0.0,
    },
}
# ====================================================

os.makedirs(OUTPUT_DIR, exist_ok=True)

# 加上硬超时与禁用内部隐式重试，彻底避免进程卡死
client = OpenAI(
    api_key=API_KEY or "not-set",  # 占位，真正开跑时 run_evaluation() 会先检查
    base_url=BASE_URL,
    timeout=60.0,
    max_retries=0,
)

# 参考 E-Eval 的 Zero-shot Answer-Only 模板
# 注意：第一行末尾的「，?」是本期实测（见 README 结果表）使用的原文，为保持可复现而原样保留
PROMPT_TEMPLATE = """以下是中国关于{subject}考试的单项选择题，?
请选出其中的正确答案。只需输出唯一正确的选项字母（A、B、C或D），
不要输出任何解释或多余内容。

{question}
A. {A}
B. {B}
C. {C}
D. {D}
答案："""


def extract_answer(text: str) -> str:
    """清洗思考标签并提取最终选项 A/B/C/D"""
    if not text:
        return "INVALID"
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if not cleaned:
        return "TRUNCATED"

    cleaned_upper = cleaned.upper()
    if cleaned_upper in ["A", "B", "C", "D"]:
        return cleaned_upper

    patterns = [
        r"(?:答案|选项|选择|选)\s*[:：为是]?\s*([A-D])\b",
        r"^\s*([A-D])[\.\、\s]",
        r"\b([A-D])\b",
    ]
    for pat in patterns:
        matches = re.findall(pat, cleaned_upper)
        if matches:
            return matches[-1]

    fallback = re.findall(r"([A-D])", cleaned_upper)
    return fallback[-1] if fallback else "INVALID"


def normalize(rec: dict) -> dict:
    """把模板格式的一条记录摊平成评测用字段（兼容旧的扁平格式）。"""
    if "choices" not in rec and "A" in rec:      # 旧格式，直接用
        rec.setdefault("uid", f"{rec.get('subject', '')}-{rec.get('id', '')}")
        rec.setdefault("answer", "")
        return rec

    meta = rec.get("meta_data") or {}
    choices = rec.get("choices") or {}
    answers = [a for a in (rec.get("answers") or []) if str(a).strip()]
    subject = rec.get("subject") or ""
    uid = meta.get("uid") or f"{subject}-{rec.get('id', '')}"
    return {
        "uid": uid,
        "subject": SUBJECT_FULL.get(subject, subject),
        "question": rec.get("question") or "",
        "A": choices.get("A", ""),
        "B": choices.get("B", ""),
        "C": choices.get("C", ""),
        "D": choices.get("D", ""),
        "answer": str(answers[0]).strip().upper() if answers else "",
        "source": rec.get("source") or meta.get("source_paper") or "",
    }


def load_dataset():
    """每个科目按固定随机种子抽取 300 题"""
    rng = random.Random(RANDOM_SEED)
    data = []

    for path in DATA_FILES:
        if not os.path.exists(path):
            print(f"[警告] 未找到数据集文件: {path}")
            continue
        with open(path, "r", encoding="utf-8") as f:
            items = [normalize(json.loads(line)) for line in f if line.strip()]

        if SAMPLE_PER_SUBJECT and len(items) > SAMPLE_PER_SUBJECT:
            items = rng.sample(items, SAMPLE_PER_SUBJECT)
        print(f"加载 {path}: 抽取 {len(items)} 题")
        data.extend(items)

    return data


def call_api_with_fallback(model: str, prompt: str, cfg: dict):
    """调用 API：若模型不支持 enable_thinking 参数，自动降级并放宽 max_tokens"""
    kwargs = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": cfg["temperature"],
        "max_tokens": cfg["max_tokens"],
    }
    if cfg.get("disable_thinking"):
        kwargs["extra_body"] = {"enable_thinking": False}

    try:
        return client.chat.completions.create(**kwargs)
    except BadRequestError as e:
        if "extra_body" in kwargs and ("enable_thinking" in str(e) or "InvalidParameter" in str(e)):
            kwargs.pop("extra_body", None)
            kwargs["max_tokens"] = max(kwargs["max_tokens"], 2048)
            return client.chat.completions.create(**kwargs)
        raise e


def eval_single_item(model: str, item: dict, cfg: dict):
    prompt = PROMPT_TEMPLATE.format(
        subject=item["subject"],
        question=item["question"],
        A=item["A"],
        B=item["B"],
        C=item["C"],
        D=item["D"],
    )
    gold = item["answer"].strip().upper()
    start_t = time.time()

    for attempt in range(3):
        try:
            resp = call_api_with_fallback(model, prompt, cfg)
            msg = resp.choices[0].message
            raw_content = msg.content or ""
            reasoning = getattr(msg, "reasoning_content", "") or ""
            finish_reason = resp.choices[0].finish_reason

            pred = extract_answer(raw_content)
            if pred == "INVALID" and finish_reason == "length":
                pred = "TRUNCATED"

            latency = round(time.time() - start_t, 3)
            usage = resp.usage
            total_tokens = usage.total_tokens if usage else 0
            completion_tokens = usage.completion_tokens if usage else 0

            return {
                "uid": item["uid"],
                "subject": item["subject"],
                "gold": gold,
                "pred": pred,
                "is_correct": int(pred == gold),
                "finish_reason": finish_reason,
                "raw_output": raw_content[:200],
                "has_reasoning": bool(reasoning or "<think>" in raw_content),
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "latency": latency,
            }
        except Exception as e:
            time.sleep(2 * (attempt + 1))
            if attempt == 2:
                return {
                    "uid": item["uid"],
                    "subject": item["subject"],
                    "gold": gold,
                    "pred": "ERROR",
                    "is_correct": 0,
                    "finish_reason": "error",
                    "raw_output": str(e)[:200],
                    "has_reasoning": False,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "latency": -1,
                }


def run_evaluation():
    if not API_KEY:
        raise SystemExit(
            "缺少环境变量 DASHSCOPE_API_KEY。\n"
            "  PowerShell:  $env:DASHSCOPE_API_KEY = \"<your-key>\"\n"
            "  bash:        export DASHSCOPE_API_KEY=<your-key>\n"
            "如果用的是别的 OpenAI 兼容平台，同时设置 OPENAI_BASE_URL。"
        )

    dataset = load_dataset()
    print(f"共加载题目 {len(dataset)} 道（随机种子: {RANDOM_SEED}）。")
    summary_rows = []

    for model, cfg in MODEL_CONFIGS.items():
        safe_name = model.replace("/", "_")
        out_path = os.path.join(OUTPUT_DIR, f"{safe_name}.jsonl")

        # 断点续传：只跳过非 ERROR 的历史记录，报错题自动重跑
        done_uids = set()
        results = []
        if os.path.exists(out_path):
            with open(out_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        r = json.loads(line)
                        results.append(r)
                        if r.get("pred") != "ERROR":
                            done_uids.add(r["uid"])

        todo = [item for item in dataset if item["uid"] not in done_uids]
        print(f"\n>>> 开始评测: {model} | 配置: {cfg} | 已完成 {len(done_uids)}，待测 {len(todo)}")

        if todo:
            with open(out_path, "a", encoding="utf-8") as f_out:
                with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                    futures = {
                        executor.submit(eval_single_item, model, item, cfg): item
                        for item in todo
                    }
                    for future in tqdm(as_completed(futures), total=len(todo), desc=model):
                        res = future.result()
                        results.append(res)
                        f_out.write(json.dumps(res, ensure_ascii=False) + "\n")
                        f_out.flush()

        # 按 uid 去重（保留最新一次结果），避免重跑报错题导致重复统计
        df = pd.DataFrame(results).drop_duplicates(subset=["uid"], keep="last")
        valid_latency = df[df["latency"] > 0]["latency"]

        row = {"Model": model, "总题数": len(df)}
        for subj in ["高中物理", "高中化学", "高中生物"]:
            sub_df = df[df["subject"] == subj]
            row[subj] = round(sub_df["is_correct"].mean() * 100, 2) if len(sub_df) else 0.0

        row["总准确率(%)"] = round(df["is_correct"].mean() * 100, 2)
        row["截断率(%)"] = round((df["pred"] == "TRUNCATED").mean() * 100, 2)
        row["无效/报错(%)"] = round(df["pred"].isin(["INVALID", "ERROR"]).mean() * 100, 2)
        row["平均输出Token"] = round(df["completion_tokens"].mean(), 1)
        row["平均耗时(s)"] = round(valid_latency.mean(), 2) if len(valid_latency) else -1
        summary_rows.append(row)

    summary_df = pd.DataFrame(summary_rows)
    csv_path = os.path.join(OUTPUT_DIR, "midterm_summary.csv")
    summary_df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    print("\n================ 期中基础测评汇总结果 ================")
    print(summary_df.to_string(index=False))
    print(f"\n汇总表已保存至: {csv_path}")


if __name__ == "__main__":
    run_evaluation()