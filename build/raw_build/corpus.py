# -*- coding: utf-8 -*-
"""原始题库的索引、文本抽取与试卷-答案配对。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile
from collections import defaultdict
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

import docx

from raw_build.config import INDEX_PATH, PAPER_ROOT

ROOT = PAPER_ROOT
HERE = os.path.dirname(os.path.abspath(__file__))

SUBJ_CN = {"化学": "高中化学", "物理": "高中物理", "生物": "高中生物"}
OTHER_SUBJECTS = ("语文", "数学", "英语", "历史", "地理", "政治", "日语", "物理", "化学", "生物")

KIND_WORDS = [
    ("解析", ("解析版", "精品解析", "解析")),
    ("原卷", ("原卷版", "原卷")),
    ("答案", ("参考答案", "答案", "评分细则", "评分标准")),
    ("答题卡", ("答题卡",)),
    ("课件", ("课件", "讲评")),
]

STRIP_RE = re.compile(
    r"【[^】]{0,24}】|（全）|\(全\)|全科|含答案|含解析|含听力|Word版|WORD版|word版|PDF版|pdf版|"
    r"原卷版|解析版|精品解析|参考答案|答案及解析|答案|解析|评分细则|评分标准|答题卡|"
    r"试题|试卷|化学|物理|生物|高三|高三年级|上学期|下学期|月考|联考|考试", re.I)


def kind_of(name: str) -> str:
    for k, words in KIND_WORDS:
        if any(w in name for w in words):
            return k
    return "试题"


def subject_of(path: str) -> Optional[str]:
    name = os.path.basename(path)
    for cn in SUBJ_CN:
        if cn in name:
            return SUBJ_CN[cn]
    # 文件名明确是别的学科（语文/数学/英语…）就不能靠目录名兜底，
    # 否则会混进"数学化学""语文化学"这类合卷目录里的非本学科试卷
    if any(o in name for o in OTHER_SUBJECTS):
        return None
    for cn in SUBJ_CN:  # 退化到目录名
        if cn in os.path.basename(os.path.dirname(path)):
            return SUBJ_CN[cn]
    return None


def exam_name(path: str) -> str:
    """从文件名还原考试名（去掉类型词与扩展名），用于展示与去重。"""
    name = os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"【[^】]{0,24}】", "", name)
    name = re.sub(r"(解析版|原卷版|精品解析|参考答案|答案及解析|答案|解析|评分细则|评分标准)$", "", name)
    name = re.sub(r"[\s\-—–_、，,。.（）()\[\]【】+＋·]+", "", name)
    return name[:80] or os.path.basename(path)


def exam_key(path: str, subject: str) -> str:
    name = exam_name(path)
    name = STRIP_RE.sub("", name)
    name = re.sub(r"[\s\-—–_、，,。.（）()\[\]【】+＋·]+", "", name)
    return hashlib.sha1(f"{subject}|{name}".encode("utf-8")).hexdigest()[:16]


def _root_sig(root: str) -> str:
    """索引缓存的根目录指纹：换题库目录后自动重建，避免读到旧索引。"""
    return hashlib.sha1(os.path.abspath(root).encode("utf-8")).hexdigest()[:16]


def build_index(force: bool = False, root: Optional[str] = None) -> List[dict]:
    root = root or ROOT
    sig = _root_sig(root)
    sig_path = INDEX_PATH + ".root"

    if os.path.exists(INDEX_PATH) and not force:
        try:
            cached_sig = open(sig_path, "r", encoding="utf-8").read().strip()
        except OSError:
            cached_sig = ""          # 老版本没有指纹文件
        if cached_sig == sig:
            with open(INDEX_PATH, "r", encoding="utf-8") as f:
                rows = [json.loads(l) for l in f if l.strip()]
            if rows:
                return rows
        elif not cached_sig:
            # 兼容旧缓存：认下这份索引并补写指纹
            with open(INDEX_PATH, "r", encoding="utf-8") as f:
                rows = [json.loads(l) for l in f if l.strip()]
            if rows:
                with open(sig_path, "w", encoding="utf-8") as f:
                    f.write(sig)
                return rows
        else:
            print(f"题库目录变了（{root}），重建索引…")
            force = True

    rows: List[dict] = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            if fn.startswith("~$"):
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (".docx", ".pdf", ".doc"):
                continue
            path = os.path.join(dirpath, fn)
            subj = subject_of(path)
            if not subj:
                continue
            rel = os.path.relpath(path, root)
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0  # 个别文件名带尾随空格，Windows 上无法 stat
            rows.append({
                "path": path, "rel": rel, "ext": ext,
                "month": rel.split(os.sep)[0],
                "subject": subj, "kind": kind_of(fn),
                "exam": exam_key(path, subj), "exam_name": exam_name(path),
                "dir": os.path.relpath(dirpath, root),
                "size": size,
            })

    os.makedirs(HERE, exist_ok=True)
    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(sig_path, "w", encoding="utf-8") as f:
        f.write(sig)
    return rows


# ---------------- 文本抽取 ----------------

def _iter_paragraph_text(p):
    """按文档顺序拼接 w:t 与 m:t，保住 OMML 公式（python-docx 的 .text 会丢公式）。"""
    parts = []
    for node in p._p.iter():
        tag = node.tag
        if tag.endswith("}t") and node.text:
            parts.append(node.text)
    return "".join(parts).strip()


def _has_image(p) -> bool:
    return bool(p._p.xpath(".//w:drawing")) or bool(p._p.xpath(".//w:pict"))


def extract_docx(path: str) -> List[Tuple[str, bool]]:
    """返回 [(文本, 是否含图片)]，段落与表格按文档顺序展开。"""
    d = docx.Document(path)
    out: List[Tuple[str, bool]] = []
    for p in d.paragraphs:
        text = _iter_paragraph_text(p)
        img = _has_image(p)
        if text or img:
            out.append((text, img))
    for tb in d.tables:
        for row in tb.rows:
            cells = []
            for cell in row.cells:
                ct = " ".join(_iter_paragraph_text(p) for p in cell.paragraphs if _iter_paragraph_text(p))
                if ct:
                    cells.append(ct)
            if not cells:
                continue
            # 选项表格：单元格形如 A / 内容 / B / 内容，或 "A. 内容"
            buf: List[str] = []
            for c in cells:
                if re.fullmatch(r"[A-D]", c.strip()):
                    if buf:
                        out.append((" ".join(buf), False))
                    buf = [c.strip() + ". "]
                elif re.match(r"^[A-D]\s*[.．、]", c.strip()):
                    if buf:
                        out.append((" ".join(buf), False))
                    buf = [c.strip()]
                elif buf:
                    buf.append(c.strip())
                else:
                    buf = [c.strip()]
            if buf:
                out.append((" ".join(buf), False))
    return out


def extract_docx_plain(path: str) -> str:
    return "\n".join(t for t, _ in extract_docx(path))


def extract_pdf_text(path: str, max_pages: int = 6) -> str:
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # type: ignore
        except ImportError:
            return ""
    try:
        doc = pymupdf.open(path)
        try:
            n = min(max_pages, len(doc))
            return "".join(doc[i].get_text("text") for i in range(n))
        finally:
            doc.close()
    except Exception:
        return ""


def is_usable_docx(path: str) -> Tuple[bool, int]:
    """快速判断 docx 是否含可解析文字（扫描件转 Word 会退化成整页图片）。"""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
    except Exception:
        return False, 0
    chars = len(re.findall(r"<w:t[ >]", xml))
    return chars > 100, chars


# ---------------- 配对 ----------------

class Corpus:
    def __init__(self, rows: Optional[List[dict]] = None, root: Optional[str] = None):
        self.rows = rows if rows is not None else build_index(root=root)
        self.by_dir: Dict[str, List[dict]] = defaultdict(list)
        self.by_exam: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        for r in self.rows:
            self.by_dir[r["dir"]].append(r)
            self.by_exam[(r["subject"], r["exam"])].append(r)

    def candidates(self, paper: dict) -> Tuple[Optional[dict], Optional[dict]]:
        """返回 (答案文件, 解析文件)。同目录优先，同考试组兜底；docx 优先于 pdf。"""
        def pick(records: List[dict], kinds: Iterable[str]) -> List[dict]:
            out = [r for r in records
                   if r["kind"] in kinds and r["path"] != paper["path"]
                   and r["subject"] == paper["subject"]]
            out.sort(key=lambda r: (r["ext"] != ".docx", r["kind"] != "答案", r["size"]))
            return out

        pools = [self.by_dir[paper["dir"]], self.by_exam[(paper["subject"], paper["exam"])]]
        answer = solution = None
        for pool in pools:
            if answer is None:
                cand = pick(pool, ("答案",))
                answer = cand[0] if cand else None
            if solution is None:
                cand = pick(pool, ("解析",))
                solution = cand[0] if cand else None
            if answer or solution:
                break
        return answer, solution
