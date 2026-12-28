"""
多格式法律文档解析、确定性正则元数据抽取、可选 AI 摘要归纳与中文分块引擎
"""
import asyncio
import datetime
import io
import logging
import os
import re
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MIN_VALID_TEXT_CHARS = 20

# 面向本地 BAAI/bge-small-zh (512 tokens 上限) 的中文分块参数
CHUNK_SIZE = 380
CHUNK_OVERLAP = 60
ZH_SEPARATORS = ["\n\n", "\n", "。", "；", "！", "？", "，", " ", ""]

_CN_DIGIT = {
    "〇": 0, "零": 0, "○": 0, "Ｏ": 0, "O": 0,
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9,
}

_CASE_NUMBER_RE = re.compile(
    r"[（(]\s*(?:19|20)\d{2}\s*[）)]\s*[\u4e00-\u9fff0-9]{1,12}?"
    r"(?:民|刑|行|赔|执|破|知|劳|仲|商|海|金|特|辖|督|协)"
    r"[\u4e00-\u9fff]{0,8}?\s*第?\s*\d+\s*号"
)

_COURT_RE = re.compile(
    r"([\u4e00-\u9fff]{2,30}(?:人民法院|劳动人事争议仲裁委员会|仲裁委员会))"
)

_ARABIC_DATE_RE = re.compile(
    r"((?:19|20)\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"
)

_CN_DATE_RE = re.compile(
    r"([〇零○ＯO一二三四五六七八九]{4})\s*年\s*([一二三四五六七八九十]{1,3})\s*月\s*([一二三四五六七八九十]{1,3})\s*日"
)

_LAW_RE = re.compile(
    r"《([^《》\n]{2,40})》\s*(第[一二三四五六七八九十百千万零〇0-9]+条(?:第[一二三四五六七八九十0-9]+款)?)"
)


def _cn_to_int(s: str) -> Optional[int]:
    """将 1~31 的中文数字（如 '六'、'十'、'十五'、'二十三'、'三十一'）转为整数。"""
    s = s.strip()
    if not s:
        return None
    if s == "十":
        return 10
    if "十" in s:
        left, right = s.split("十", 1)
        tens = _CN_DIGIT.get(left, 1) if left else 1
        ones = _CN_DIGIT.get(right, 0) if right else 0
        return tens * 10 + ones
    if len(s) == 1 and s in _CN_DIGIT:
        return _CN_DIGIT[s]
    return None


def _parse_date_from_text(text: str) -> Optional[str]:
    """优先从文书落款处（末尾 600 字）提取裁判日期，再回退全文搜索。"""
    segments = [text[-600:], text]
    for seg in segments:
        # 优先匹配中文落款日期（取最后一个，最接近落款）
        cn_matches = list(_CN_DATE_RE.finditer(seg))
        if cn_matches:
            m = cn_matches[-1]
            y_str = "".join(str(_CN_DIGIT.get(ch, "")) for ch in m.group(1))
            month = _cn_to_int(m.group(2))
            day = _cn_to_int(m.group(3))
            if len(y_str) == 4 and month and day:
                try:
                    return datetime.date(int(y_str), month, day).isoformat()
                except ValueError:
                    pass

        ar_matches = list(_ARABIC_DATE_RE.finditer(seg))
        if ar_matches:
            m = ar_matches[-1]
            try:
                return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
            except ValueError:
                pass
    return None


def _infer_case_type(case_number: Optional[str], head_text: str) -> Optional[str]:
    target = f"{case_number or ''} {head_text[:500]}"
    if any(k in target for k in ("劳人仲", "劳动争议", "劳动仲裁")):
        return "劳动争议"
    if any(k in target for k in ("知民", "知行", "知识产权")):
        return "知识产权"
    if any(k in target for k in ("海商", "海事")):
        return "海事海商"
    if any(k in target for k in ("刑初", "刑终", "刑申", "刑事判决", "刑事裁定")):
        return "刑事"
    if any(k in target for k in ("行初", "行终", "行申", "行政判决", "行政裁定")):
        return "行政"
    if any(k in target for k in ("民初", "民终", "民申", "民再", "民事判决", "民事裁定", "民事调解")):
        return "民事"
    return None


def _extract_fallback_summary(text: str) -> str:
    """无 LLM 时的规则摘要：优先定位「裁判要旨 / 本院认为 / 仲裁庭认为 / 判决如下」核心段落。"""
    for marker in ("裁判要旨", "本院认为", "仲裁庭认为", "仲裁委员会认为", "判决如下", "裁决如下"):
        idx = text.find(marker)
        if idx != -1:
            snippet = " ".join(text[idx: idx + 300].split())
            return snippet[:220]
    cleaned = " ".join(text.split())
    return cleaned[:200]


def extract_text_from_bytes(filename: str, raw_bytes: bytes) -> str:
    """解析 PDF / DOCX / TXT / MD 字节流为规范化纯文本。"""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext == ".doc":
        raise ValueError("暂不支持旧版 .doc 二进制格式，请先另存为 .docx 或 .pdf 后上传")
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("仅支持上传 .pdf、.docx、.txt、.md 格式的文档")
    if not raw_bytes:
        raise ValueError("上传的文件为空")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("文件大小超过 10MB 上限")

    text = ""
    if ext == ".pdf":
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
            text = "\n\n".join(p for p in pages if p)
        except Exception as e:
            raise ValueError(f"PDF 解析失败：{e}") from e
    elif ext == ".docx":
        import docx
        try:
            doc = docx.Document(io.BytesIO(raw_bytes))
            parts: List[str] = []
            for p in doc.paragraphs:
                if p.text and p.text.strip():
                    parts.append(p.text.strip())
            for table in doc.tables:
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                    if cells:
                        # 去除合并单元格产生的相邻重复值
                        deduped = [cells[0]] + [c for i, c in enumerate(cells[1:], 1) if c != cells[i - 1]]
                        parts.append(" | ".join(deduped))
            text = "\n".join(parts)
        except Exception as e:
            raise ValueError(f"DOCX 解析失败：{e}") from e
    else:
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                text = raw_bytes.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw_bytes.decode("utf-8", errors="replace")

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    if len(re.sub(r"\s+", "", text)) < MIN_VALID_TEXT_CHARS:
        raise ValueError("文档有效文本不足 20 字，无法入库（扫描版图片 PDF 暂不支持 OCR）")
    return text


def extract_metadata_by_rules(text: str, filename: str = "") -> Dict:
    """确定性规则/正则抽取结构化元数据（零幻觉、毫秒级、离线可用）。"""
    base_title = os.path.splitext(os.path.basename(filename or ""))[0].strip() or "未命名法律文档"
    first_lines = [ln.strip() for ln in text.splitlines()[:6] if ln.strip()]
    # 若文件名过于通用且正文首行像可读标题，可优先取首行；否则以清洗后的文件名作默认标题
    title = base_title[:200]
    if base_title.lower().startswith(("document", "untitled", "新建")) and first_lines:
        title = first_lines[0][:200]

    # 1. 案号
    cn_match = _CASE_NUMBER_RE.search(text[:1500]) or _CASE_NUMBER_RE.search(text)
    case_number = re.sub(r"\s+", "", cn_match.group(0)) if cn_match else None

    # 2. 审理法院 / 仲裁委（优先文书开头，其次落款）
    court_match = _COURT_RE.search(text[:800]) or _COURT_RE.search(text[-600:])
    court = court_match.group(1) if court_match else None

    # 3. 裁判日期
    judgment_date = _parse_date_from_text(text)

    # 4. 案件类型
    case_type = _infer_case_type(case_number, text[:600])

    # 5. 引用法条（严格来自原文，去重保序，最多 15 条）
    laws: List[str] = []
    seen_laws = set()
    for m in _LAW_RE.finditer(text):
        law_item = f"《{m.group(1).strip()}》{m.group(2).strip()}"
        if law_item not in seen_laws:
            seen_laws.add(law_item)
            laws.append(law_item)
            if len(laws) >= 15:
                break

    # 6. 规则兜底摘要
    fallback_summary = _extract_fallback_summary(text)

    return {
        "title": title,
        "case_number": case_number,
        "court": court,
        "case_type": case_type,
        "judgment_date": judgment_date,
        "laws": laws,
        "summary": fallback_summary,
    }


def split_legal_text(text: str, chunk_size: int = CHUNK_SIZE, chunk_overlap: int = CHUNK_OVERLAP) -> List[str]:
    """按中文法律段落与标点边界切分长文本，确保每块安全落在 bge-small-zh 512 token 窗口内。"""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=ZH_SEPARATORS,
        length_function=len,
    )
    chunks = [c.strip() for c in splitter.split_text(cleaned) if c and c.strip()]
    return chunks or [cleaned[:chunk_size]]


def _select_summary_context(text: str) -> str:
    """为 AI 提炼摘要挑选最有信息量的段落（优先『本院认为 + 判决如下』，否则首尾采样）。"""
    for marker in ("本院认为", "仲裁庭认为", "裁判要旨"):
        idx = text.find(marker)
        if idx != -1:
            return text[max(0, idx - 150): idx + 2400]
    if len(text) <= 2400:
        return text
    return f"{text[:1400]}\n...\n{text[-1000:]}"


async def generate_ai_summary(text: str, title: str = "") -> Optional[str]:
    """可选调用 LLM 提炼 100~180 字核心裁判要旨/文档摘要；任何异常均静默回退规则摘要。"""
    try:
        from app.llm.model_client import get_llm
        excerpt = _select_summary_context(text)
        prompt = (
            "你是专业法律知识库整理专家。请严格依据以下法律文档片段，"
            "提炼一段 100~180 字的中文核心摘要（如为裁判文书，请概括核心争议焦点与裁判结果；"
            "如为法规或合同模板，请概括适用范围与核心要点）。"
            "严禁编造原文未提及的案号、金额或法条，直接输出摘要正文，不要加任何前缀标题。\n\n"
            f"文档标题：{title}\n文档片段：\n{excerpt}"
        )
        llm = get_llm()
        resp = await asyncio.wait_for(llm.ainvoke(prompt), timeout=25)
        summary = (getattr(resp, "content", None) or str(resp)).strip()
        return summary[:400] if summary else None
    except Exception as e:
        logger.warning("AI 摘要生成降级为规则摘要: %s", e)
        return None
