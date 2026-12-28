"""文书生成与历史文书管理 API 路由

路由声明顺序约束：
所有静态路由（/templates、/history、/generate、/generate/stream）必须位于
动态路由（/{doc_id}）之前，防止被路径参数遮蔽。
"""
import json
import logging
import uuid
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.agents.document_agent import DocumentAgent
from app.agents.retriever_agent import get_retrieval_agent
from app.dependencies import get_current_user
from app.models.User import User
from app.models.document import GeneratedDocument

logger = logging.getLogger(__name__)
router = APIRouter()

# 与 DocumentAgent._format_references 实际注入 prompt 的引用上限对齐，并裁剪正文摘录防 JSONB 膨胀
MAX_DOC_REFERENCES = 2
MAX_REF_EXCERPT_LEN = 300

TEMPLATES_LIST = [
    {"type": "起诉状", "description": "民事起诉状"},
    {"type": "答辩状", "description": "民事答辩状"},
    {"type": "合同", "description": "各类合同"},
    {"type": "律师函", "description": "律师催告函"},
    {"type": "上诉状", "description": "民事上诉状"},
]
TEMPLATE_DESC_MAP = {t["type"]: t["description"] for t in TEMPLATES_LIST}
PRIMARY_PARTY_KEYS = ("原告", "申请人", "甲方", "委托人", "答辩人", "上诉人")


class DocumentGenerateRequest(BaseModel):
    document_type: str
    query: str
    params: Dict = {}
    use_references: bool = True


class DocumentGenerateResponse(BaseModel):
    id: Optional[str] = None
    title: Optional[str] = None
    created_at: Optional[str] = None
    content: str
    document_type: str
    references: List[Dict]


def _slim_references(references: Optional[List[Dict]]) -> List[Dict]:
    """裁剪检索引用：只保留核心元数据与前 300 字摘录，避免整篇裁判文书全文写入 JSONB。"""
    if not references:
        return []
    slimmed: List[Dict] = []
    for ref in references[:MAX_DOC_REFERENCES]:
        if not isinstance(ref, dict):
            continue
        raw_content = ref.get("content") or ""
        excerpt = raw_content[:MAX_REF_EXCERPT_LEN] if isinstance(raw_content, str) else ""
        item = {
            "id": ref.get("id"),
            "title": ref.get("title"),
            "case_number": ref.get("case_number"),
            "court": ref.get("court"),
            "judgment_date": ref.get("judgment_date"),
            "summary": ref.get("summary"),
            "content": excerpt,
        }
        slimmed.append({k: v for k, v in item.items() if v is not None})
    return slimmed


def _build_document_title(document_type: str, query: str, params: Optional[Dict]) -> str:
    """基于文书类型、核心当事人与需求摘要生成不超过 200 字的可读标题。"""
    type_label = TEMPLATE_DESC_MAP.get(document_type, document_type or "法律文书")
    clean_query = " ".join((query or "").split())
    party = ""
    if isinstance(params, dict):
        for key in PRIMARY_PARTY_KEYS:
            val = params.get(key)
            if val is not None and str(val).strip():
                party = str(val).strip()[:24]
                break

    if party and clean_query:
        title = f"{type_label} · {party} — {clean_query[:24]}"
    elif party:
        title = f"{type_label} · {party}"
    elif clean_query:
        title = f"{type_label} · {clean_query[:32]}"
    else:
        title = type_label
    return title[:200]


async def _save_generated_document(
    user_obj: User,
    document_type: str,
    query: str,
    params: Optional[Dict],
    content: str,
    slim_refs: List[Dict],
) -> GeneratedDocument:
    title = _build_document_title(document_type, query, params)
    return await GeneratedDocument.create(
        user=user_obj,
        title=title,
        document_type=document_type,
        query=query,
        content=content,
        params=params or {},
        doc_references=slim_refs,
    )


def _parse_doc_uuid(doc_id: str) -> uuid.UUID:
    """校验路径中的 UUID 格式，非法字符串直接按 404 处理，防止裸传 UUIDField 触发 500。"""
    try:
        return uuid.UUID(str(doc_id))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=404, detail="文书不存在")


async def _get_owned_document(doc_id: str, user_info: dict) -> GeneratedDocument:
    doc_uuid = _parse_doc_uuid(doc_id)
    doc = await GeneratedDocument.get_or_none(id=doc_uuid)
    if doc is None or str(doc.user_id) != str(user_info["user_id"]):
        raise HTTPException(status_code=404, detail="文书不存在")
    return doc


'''----------------- 1. 文书模板列表（静态公开） ----------------'''
@router.get("/templates")
async def get_templates():
    return {"templates": TEMPLATES_LIST}


'''----------------- 2. 当前用户历史文书列表（静态鉴权） ----------------'''
@router.get("/history")
async def list_document_history(
    document_type: Optional[str] = Query(None, description="按文书类型筛选"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user=Depends(get_current_user),
):
    base_qs = GeneratedDocument.filter(user_id=user["user_id"])
    all_total = await base_qs.count()

    qs = base_qs.filter(document_type=document_type) if document_type else base_qs
    total = await qs.count() if document_type else all_total

    # 列表接口仅取摘要列，不加载大字段 content 与 doc_references
    rows = (
        await qs.order_by("-created_at")
        .offset(offset)
        .limit(limit)
        .values("id", "title", "document_type", "query", "created_at")
    )
    items = [
        {
            "id": str(r["id"]),
            "title": r["title"] or r["document_type"] or "未命名文书",
            "document_type": r["document_type"],
            "query_preview": (r["query"] or "")[:80],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
        }
        for r in rows
    ]
    return {
        "documents": items,
        "total": total,
        "all_total": all_total,
        "limit": limit,
        "offset": offset,
    }


'''----------------- 3. 生成法律文书---非流式（静态鉴权） ----------------'''
@router.post("/generate", response_model=DocumentGenerateResponse)
async def generate(request: DocumentGenerateRequest, user=Depends(get_current_user)):
    user_obj = await User.get(id=user["user_id"])
    agent = DocumentAgent()
    retrieval_agent = await get_retrieval_agent()

    references = []
    if request.use_references:
        references = await retrieval_agent.retrieve(query=request.query, top_k=3)

    results = await agent.generate(
        document_type=request.document_type,
        params=request.params,
        query=request.query,
        references=references,
    )

    content = results["content"] or ""
    slim_refs = _slim_references(results.get("references") or references)

    saved_doc = None
    if content.strip():
        try:
            saved_doc = await _save_generated_document(
                user_obj=user_obj,
                document_type=results["document_type"],
                query=request.query,
                params=request.params,
                content=content,
                slim_refs=slim_refs,
            )
        except Exception:
            logger.exception("非流式文书生成落库失败")

    return DocumentGenerateResponse(
        id=str(saved_doc.id) if saved_doc else None,
        title=saved_doc.title if saved_doc else None,
        created_at=saved_doc.created_at.isoformat() if (saved_doc and saved_doc.created_at) else None,
        content=content,
        document_type=results["document_type"],
        references=slim_refs,
    )


'''----------------- 4. 生成法律文书---流式（静态鉴权） ----------------'''
@router.post("/generate/stream")
async def generate_document_stream(request: DocumentGenerateRequest, user=Depends(get_current_user)):
    user_obj = await User.get(id=user["user_id"])

    async def generate():
        try:
            agent = DocumentAgent()
            retrieval_agent = await get_retrieval_agent()
            references = []
            if request.use_references:
                references = await retrieval_agent.retrieve(query=request.query, top_k=3)

            full_text = ""
            async for chunk in agent.astream_generate(
                request.document_type,
                request.params,
                request.query,
                references,
            ):
                token = chunk.content
                if token:
                    full_text += token
                    yield f"data: {json.dumps({'content': token}, ensure_ascii=False)}\n\n"

            slim_refs = _slim_references(references)

            # 完整生成结束后独立 try/except 落库：偶发入库失败只记日志，绝不污染已推流完毕的正文
            if full_text.strip():
                saved_doc = None
                try:
                    saved_doc = await _save_generated_document(
                        user_obj=user_obj,
                        document_type=request.document_type,
                        query=request.query,
                        params=request.params,
                        content=full_text,
                        slim_refs=slim_refs,
                    )
                except Exception:
                    logger.exception("流式文书生成落库失败")

                if saved_doc is not None:
                    meta_payload = {
                        "document_id": str(saved_doc.id),
                        "title": saved_doc.title,
                        "created_at": saved_doc.created_at.isoformat() if saved_doc.created_at else None,
                    }
                    yield f"data: {json.dumps(meta_payload, ensure_ascii=False)}\n\n"

            if slim_refs:
                yield f"data: {json.dumps({'references': slim_refs}, ensure_ascii=False)}\n\n"

            yield "data: [DONE]\n\n"

        except Exception as e:
            logger.exception("Document stream error")
            yield f"data: {json.dumps({'content': f'生成失败：{e}'}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


'''----------------- 5. 获取单篇历史文书详情（动态鉴权） ----------------'''
@router.get("/{doc_id}")
async def get_document_detail(doc_id: str, user=Depends(get_current_user)):
    doc = await _get_owned_document(doc_id, user)
    return {
        "id": str(doc.id),
        "title": doc.title or doc.document_type or "未命名文书",
        "document_type": doc.document_type,
        "query": doc.query or "",
        "content": doc.content or "",
        "params": doc.params if isinstance(doc.params, dict) else {},
        "references": doc.doc_references if isinstance(doc.doc_references, list) else [],
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


'''----------------- 6. 删除单篇历史文书（动态鉴权） ----------------'''
@router.delete("/{doc_id}")
async def delete_document(doc_id: str, user=Depends(get_current_user)):
    doc = await _get_owned_document(doc_id, user)
    await doc.delete()
    return {"message": "文书已删除"}
