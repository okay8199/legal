"""
法律知识库入库、双写同步（PostgreSQL + ChromaDB）与 BM25 热更新服务

被在线管理接口（api/admin.py）与离线建索引脚本（scripts/build_index.py）共同复用。
"""
import asyncio
import datetime
import json
import logging
import uuid
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException
from langchain_core.documents import Document
from tortoise.exceptions import IntegrityError

from app.agents.retriever_agent import refresh_retrieval_index
from app.models.Case import Case
from app.rag.document_parser import (
    extract_metadata_by_rules,
    extract_text_from_bytes,
    generate_ai_summary,
    split_legal_text,
)
from app.rag.vector_store import VectorStoreManager

logger = logging.getLogger(__name__)


def _parse_iso_date(raw: Optional[str]) -> Optional[datetime.date]:
    if not raw or not str(raw).strip():
        return None
    text = str(raw).strip()
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"裁判日期格式不正确（需 YYYY-MM-DD）：{text}")


def _clean_scalar_metadata(meta: Dict) -> Dict:
    """确保传给 Chroma 的 metadata 均为标量类型（str/int/float/bool），过滤 None 值。"""
    cleaned = {}
    for k, v in meta.items():
        if v is None:
            continue
        if isinstance(v, (list, dict)):
            cleaned[k] = json.dumps(v, ensure_ascii=False)
        elif isinstance(v, (str, int, float, bool)):
            cleaned[k] = v
        else:
            cleaned[k] = str(v)
    return cleaned


def build_case_documents(case: Case) -> Tuple[List[Document], List[str]]:
    """将一条 PostgreSQL Case 记录切分为适合 bge-small-zh 的多个 Chroma Document 分块。"""
    case_id = str(case.id)
    body_parts = [p for p in (case.summary, case.content) if p and str(p).strip()]
    full_body = "\n".join(body_parts).strip() or (case.title or "")

    text_chunks = split_legal_text(full_body)
    if not text_chunks:
        text_chunks = [case.title or "法律文档"]

    total_chunks = len(text_chunks)
    base_meta = _clean_scalar_metadata(
        {
            "id": case_id,
            "case_id": case_id,
            "title": case.title or "",
            "case_number": case.case_number,
            "court": case.court,
            "case_type": case.case_type,
            "judgment_date": case.judgment_date.isoformat() if case.judgment_date else None,
            "summary": (case.summary or "")[:300],
            "laws": case.laws if case.laws else None,
            "chunk_count": total_chunks,
        }
    )

    documents: List[Document] = []
    doc_ids: List[str] = []
    title_prefix = f"{case.title}\n" if case.title else ""

    for idx, chunk in enumerate(text_chunks):
        meta = dict(base_meta)
        meta["chunk_index"] = idx
        # 首块附带标题上下文增强语义匹配；后续块也保留精简标题前缀防止跨段指代丢失
        page_text = f"{title_prefix}{chunk}" if title_prefix and not chunk.startswith(case.title or "") else chunk
        documents.append(Document(page_content=page_text, metadata=meta))
        doc_ids.append(f"{case_id}::chunk_{idx}")

    return documents, doc_ids


async def parse_uploaded_document(
    filename: str,
    raw_bytes: bytes,
    use_ai_summary: bool = True,
) -> Dict:
    """第一步：解析上传文件 + 正则提取结构化元数据 + 可选 AI 归纳要旨，供前端表单预填确认。"""
    try:
        text = await asyncio.to_thread(extract_text_from_bytes, filename, raw_bytes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    meta = await asyncio.to_thread(extract_metadata_by_rules, text, filename)
    chunks = await asyncio.to_thread(split_legal_text, text)

    ai_used = False
    if use_ai_summary:
        ai_summary = await generate_ai_summary(text, title=meta["title"])
        if ai_summary:
            meta["summary"] = ai_summary
            ai_used = True

    return {
        "source_filename": filename,
        "title": meta["title"],
        "case_number": meta["case_number"],
        "court": meta["court"],
        "case_type": meta["case_type"],
        "judgment_date": meta["judgment_date"],
        "laws": meta["laws"],
        "summary": meta["summary"],
        "content": text,
        "char_count": len(text),
        "estimated_chunks": len(chunks),
        "ai_summary_used": ai_used,
    }


async def ingest_knowledge_document(
    *,
    title: str,
    content: str,
    admin_user_id: str,
    source_filename: Optional[str] = None,
    case_number: Optional[str] = None,
    court: Optional[str] = None,
    case_type: Optional[str] = None,
    judgment_date: Optional[str] = None,
    summary: Optional[str] = None,
    laws: Optional[List[str]] = None,
) -> Dict:
    """第二步：PostgreSQL & ChromaDB 双写（Chroma 失败则自动补偿回滚 PG）+ BM25 热刷新。"""
    clean_title = (title or "").strip()[:500]
    clean_content = (content or "").strip()
    if not clean_title:
        raise HTTPException(status_code=400, detail="文档标题不能为空")
    if len(clean_content) < 20:
        raise HTTPException(status_code=400, detail="文档正文不能少于 20 字")

    clean_case_number = (case_number or "").strip() or None
    clean_court = (court or "").strip() or None
    clean_case_type = (case_type or "").strip() or None
    clean_summary = (summary or "").strip() or " ".join(clean_content.split())[:200]
    parsed_date = _parse_iso_date(judgment_date)
    clean_laws = [str(x).strip() for x in (laws or []) if str(x).strip()] or None

    if clean_case_number and await Case.filter(case_number=clean_case_number).exists():
        raise HTTPException(status_code=400, detail=f"案号已存在：{clean_case_number}")

    try:
        uploaded_by_uuid = uuid.UUID(str(admin_user_id))
    except (ValueError, TypeError):
        uploaded_by_uuid = None

    try:
        case = await Case.create(
            title=clean_title,
            case_number=clean_case_number,
            court=clean_court,
            case_type=clean_case_type,
            judgment_date=parsed_date,
            summary=clean_summary,
            content=clean_content,
            laws=clean_laws,
            source_filename=(source_filename or "").strip()[:255] or None,
            chunk_count=0,
            uploaded_by=uploaded_by_uuid,
        )
    except IntegrityError:
        raise HTTPException(status_code=400, detail=f"案号已存在：{clean_case_number}")

    # 分块与向量嵌入在后台线程执行，防止 CPU 密集计算阻塞 FastAPI 事件循环
    try:
        docs, doc_ids = await asyncio.to_thread(build_case_documents, case)
        manager = await VectorStoreManager.create()
        await asyncio.to_thread(manager.add_documents, docs, doc_ids)
    except Exception as e:
        # 补偿回滚：向量入库失败时立即删除刚建好的 PostgreSQL 记录，杜绝双库不一致
        logger.exception("向量库写入失败，回滚删除 PostgreSQL 案例记录: %s", case.id)
        try:
            await case.delete()
        except Exception:
            logger.exception("回滚删除 PostgreSQL 案例记录失败: %s", case.id)
        raise HTTPException(status_code=500, detail=f"向量入库失败，已自动回滚：{e}")

    case.chunk_count = len(docs)
    await case.save()

    # 原子热刷新进程内共享 BM25 索引
    bm25_docs_count = await refresh_retrieval_index()

    result = case.to_dict()
    result["bm25_total_chunks"] = bm25_docs_count
    return result


async def delete_knowledge_document(case_id: str) -> Dict:
    """删除知识库文档：UUID 预校验 → 清理 Chroma 全部分块 → 删除 PG 记录 → 热刷新 BM25。"""
    try:
        parsed_uuid = uuid.UUID(str(case_id))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=404, detail="文档不存在")

    case = await Case.get_or_none(id=parsed_uuid)
    if case is None:
        raise HTTPException(status_code=404, detail="文档不存在")

    manager = await VectorStoreManager.create()
    await asyncio.to_thread(manager.delete_by_case_id, str(case.id))
    await case.delete()
    bm25_docs_count = await refresh_retrieval_index()
    return {"message": "文档及向量索引已删除", "bm25_total_chunks": bm25_docs_count}


async def reindex_all_knowledge() -> Dict:
    """将 PostgreSQL 中全量 Case 按最新分块规则重建 Chroma 向量索引并热刷新 BM25。"""
    cases = await Case.all()
    manager = await VectorStoreManager.create()
    total_chunks = 0

    for case in cases:
        await asyncio.to_thread(manager.delete_by_case_id, str(case.id))
        docs, doc_ids = await asyncio.to_thread(build_case_documents, case)
        await asyncio.to_thread(manager.add_documents, docs, doc_ids)
        if case.chunk_count != len(docs):
            case.chunk_count = len(docs)
            await case.save()
        total_chunks += len(docs)

    bm25_docs_count = await refresh_retrieval_index()
    return {
        "indexed_cases": len(cases),
        "total_chunks": total_chunks,
        "bm25_total_chunks": bm25_docs_count,
    }
