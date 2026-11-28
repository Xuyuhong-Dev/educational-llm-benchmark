# -*- coding: utf-8 -*-
"""试卷题目解析与答案解析（docx 文本行 → 结构化题目 / 答案表）。"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

import docx

Q_START = re.compile(r"^(\d{1,2})\s*[.．、]\s*(.+)$")
OPT_RE = re.compile(r"^([A-D])\s*[.．、]\s*(.*)$")
# 选项标记：前面不是字母/数字（避免切到 DNA 之外的 "C." 之类）
MARKER = re.compile(r"(?<![A-Za-z0-9])([A-D])\s*[.．、]")

SEC_CHOICE = re.compile(r"选择题|单项选择题|单选题|多项选择题|不定项")
# 题号前可能带来源标注："(2024浙江1月考题)2." "【2025模拟】3."
PREFIX_RE = re.compile(r"^[（(【\[]([^）)】\]]{2,24})[）)】\]]\s*")
PREFIX_HINT = re.compile(r"年|卷|考题|模拟|联考|期末|期中|高考|质检|调研|月考|真题")
SEC_STOP = re.compile(r"^(?:[二三四五六]\s*[、.]\s*(?:非选择|填空|解答|实验|必考|计算|综合)|"
                      r"第\s*[ⅡII2]\s*卷|非选择题|参考答案|答案与解析|【答案】)")
HEADER_JUNK = re.compile(r"^(?:绝密★?|保密|考试时间|满分|注意事项|考生须知|命题人|审题人)")
PAGE_JUNK = re.compile(r"第\s*\d+\s*页|共\s*\d+\s*页|高三[^，。]{0,8}第\s*\d+\s*页")


def clean_line(text: str) -> str:
    text = text.replace("\u3000", " ").replace("\xa0", " ").strip()
    text = PAGE_JUNK.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def split_options(line: str) -> Tuple[str, List[Tuple[str, str]]]:
    """把一行拆成 (前缀, [(选项字母, 文本)])。

    支持三种排版：每个选项独占一段、制表符分隔、以及选项之间完全没有空格
    （"…均含有核酸B.甲进入细胞…" 这种 Word 转换产物）。
    """
    marks = list(MARKER.finditer(line))
    if len(marks) >= 2:
        prefix = line[:marks[0].start()].strip()
        out: List[Tuple[str, str]] = []
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(line)
            out.append((m.group(1), line[m.end():end].strip()))
        return prefix, out
    m = OPT_RE.match(line)
    return "", [(m.group(1), m.group(2).strip())] if m else []


def parse_paper(lines: List[Tuple[str, bool]], need_header: bool = True) -> List[dict]:
    """解析试卷正文，返回题目列表（可能含多选、图题，交给质量闸门处理）。"""
    questions: List[dict] = []
    cur: Optional[dict] = None
    in_options = False
    started = False

    def flush():
        nonlocal cur
        if cur:
            cur["stem"] = re.sub(r"\s+", " ", " ".join(cur["stem"])).strip()
            questions.append(cur)
            cur = None

    for raw, has_img in lines:
        text = clean_line(raw)
        if not text:
            if cur is not None and has_img:
                cur["has_image"] = True
            continue

        if started and SEC_STOP.match(text):
            flush()
            break
        if not started:
            if need_header:
                if SEC_CHOICE.search(text) and len(text) < 120:
                    started = True
                continue
            if Q_START.match(text):
                started = True          # 没找到选择题标题时，从第一个题号开始兜底
            else:
                continue
        if HEADER_JUNK.match(text) and cur is None:
            continue

        m_pre = PREFIX_RE.match(text)
        if m_pre and PREFIX_HINT.search(m_pre.group(1)) and Q_START.match(text[m_pre.end():]):
            text = text[m_pre.end():]

        m_q = Q_START.match(text)
        if m_q and len(m_q.group(2)) > 3:
            flush()
            cur = {"num": int(m_q.group(1)), "stem": [m_q.group(2).strip()],
                   "opts": {}, "has_image": has_img}
            in_options = False
            continue
        if cur is None:
            continue

        if has_img:
            cur["has_image"] = True

        parts_prefix, parts = split_options(text)
        if len([v for _, v in parts if not v.strip()]) > 1:
            parts, parts_prefix = [], ""      # "A、B、C三点" 这类题干，不是选项
        if parts and (parts_prefix == "" or len(parts) >= 2):
            if parts_prefix and not cur["opts"]:
                cur["stem"].append(parts_prefix)
            for k, v in parts:
                cur["opts"].setdefault(k, v)
            in_options = True
            continue

        if in_options and cur["opts"]:
            last = max(cur["opts"])
            cur["opts"][last] = (cur["opts"][last] + " " + text).strip()
        else:
            cur["stem"].append(text)

    flush()
    if need_header and not started:
        return parse_paper(lines, need_header=False)
    return questions


def strip_solution_noise(lines: List[Tuple[str, bool]]) -> List[Tuple[str, bool]]:
    """解析版（菁优网）里【答案】【解析】【详解】等段落要剔掉，只留题干与选项。"""
    out: List[Tuple[str, bool]] = []
    skip = False
    for raw, img in lines:
        text = clean_line(raw)
        if not text:
            continue
        if any(k in text for k in ("【答案】", "【解析】", "【分析】", "【点睛】", "【详解】", "【解答】", "【点评】")):
            skip = True
            continue
        if Q_START.match(text):
            skip = False
        if skip:
            continue
        out.append((raw, img))
    return out


# ---------------- 答案 ----------------

_PAIR_RE = re.compile(r"(?<!\d)(\d{1,2})\s*[.．、:：]?\s*([A-D]{1,4})(?![A-Za-z0-9])")
_RANGE_RE = re.compile(r"(\d{1,2})\s*[-–—~至]\s*(\d{1,2})\s*[:：]?\s*((?:[A-D]\s*){2,})")


def parse_answer_text(text: str) -> Dict[int, str]:
    """从纯文本解析答案：支持 1.C / 1．C / 1-5 DDBBA / 1.C 2.A 3.B。"""
    keys: Dict[int, str] = {}
    text = text.replace("\u3000", " ").replace("\xa0", " ")

    for m in _RANGE_RE.finditer(text):
        start_, end_ = int(m.group(1)), int(m.group(2))
        letters = re.findall(r"[A-D]", m.group(3))
        if 0 < end_ - start_ + 1 <= 30 and len(letters) == end_ - start_ + 1:
            for i, ch in enumerate(letters):
                keys.setdefault(start_ + i, ch)

    for m in _PAIR_RE.finditer(text):
        num, ans = int(m.group(1)), m.group(2)
        if 1 <= num <= 60:
            keys.setdefault(num, ans)
    return keys


def parse_answer_docx(path: str) -> Dict[int, str]:
    """答案解析：先看表格（题号行/答案行、竖排两列），再看正文。"""
    doc = docx.Document(path)
    keys: Dict[int, str] = {}

    for table in doc.tables:
        rows = [[c.text.strip() for c in row.cells] for row in table.rows]
        # 横排：上一行题号、下一行答案
        for i in range(len(rows) - 1):
            for a, b in zip(rows[i], rows[i + 1]):
                if a.isdigit() and re.fullmatch(r"[A-D]{1,4}", b):
                    keys.setdefault(int(a), b)
        # 竖排：一列题号、一列答案
        for row in rows:
            cells = [c for c in row if c]
            for a, b in zip(cells, cells[1:]):
                if a.isdigit() and re.fullmatch(r"[A-D]{1,4}", b):
                    keys.setdefault(int(a), b)
            if len(row) >= 2 and row[0].isdigit() and re.fullmatch(r"[A-D]{1,4}", row[1].strip()):
                keys.setdefault(int(row[0]), row[1].strip())

    body = "\n".join(p.text for p in doc.paragraphs)
    for num, ans in parse_answer_text(body).items():
        keys.setdefault(num, ans)
    return keys


def parse_answer_block(text: str) -> Dict[int, str]:
    """从「参考答案」段落里抠选择题答案。

    只吃"答案型"行（数字+字母为主、无解释文字），避免把解答题解析里的
    "16.(1)A" 之类误当成第 16 题的答案。
    """
    keys: Dict[int, str] = {}
    allowed = re.compile(r"^[\s\dA-Da-d.．、:：\-–—~至()（）第题号答案共页]+$")
    for line in text.splitlines():
        s = line.strip()
        if not s or len(s) > 120 or not allowed.match(s):
            continue
        if not re.search(r"[A-Da-d]", s):
            continue
        for m in _RANGE_RE.finditer(s):
            start_, end_ = int(m.group(1)), int(m.group(2))
            letters = re.findall(r"[A-D]", m.group(3).upper())
            if 0 < end_ - start_ + 1 <= 30 and len(letters) == end_ - start_ + 1:
                for i, ch in enumerate(letters):
                    keys.setdefault(start_ + i, ch)
        for num, ans in _PAIR_RE.findall(s):
            n = int(num)
            if 1 <= n <= 60:
                keys.setdefault(n, ans.upper())
    return keys


def parse_solution_answers(lines: List[Tuple[str, bool]]) -> Dict[int, str]:
    """菁优网解析版：题目后跟【答案】A，或【答案】1. C 2. A。"""
    keys: Dict[int, str] = {}
    last_num = 0
    for raw, _ in lines:
        text = clean_line(raw)
        if not text:
            continue
        m = Q_START.match(text)
        if m:
            last_num = int(m.group(1))
        if "【答案】" not in text:
            continue
        tail = text.split("【答案】", 1)[1].strip()
        pairs = [(int(n), a) for n, a in re.findall(r"(\d{1,2})\s*[.．、:：]?\s*([A-D]{1,4})(?![A-Za-z])", tail)]
        if pairs:
            for n, a in pairs:
                keys.setdefault(n, a)
        else:
            m2 = re.match(r"^([A-D]{1,4})(?![A-Za-z])", tail)
            if m2 and last_num:
                keys.setdefault(last_num, m2.group(1))
    return keys


def is_solution_doc(path: str) -> bool:
    return "解析" in path or "详解" in path
