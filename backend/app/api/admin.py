"""
管理员后台 API 路由（全部受 require_admin 保护）：
1. 知识库文档解析预填、双写入库、列表查询、删除与全量重建索引
2. 系统用户列表查询与启用/禁用（is_activate）开关控制
"""
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from tortoise.expressions import Q

from app.dependencies import require_admin
from app.models.Case import Case
from app.models.User import User
from app.rag.document_parser import MAX_UPLOAD_BYTES
from app.service.knowledge_service import (
    delete_knowledge_document,
    ingest_knowledge_document,
    parse_uploaded_document,
    reindex_all_knowledge,
)

router = APIRouter()


class KnowledgeIngestRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    content: str = Field(..., min_length=20)
    source_filename: Optional[str] = Field(None, max_length=255)
    case_number: Optional[str] = Field(None, max_length=100)
    court: Optional[str] = Field(None, max_length=200)
    case_type: Optional[str] = Field(None, max_length=50)
    judgment_date: Optional[str] = Field(None, max_length=20)
    summary: Optional[str] = None
    laws: Optional[List[str]] = None


class UpdateUserStatusRequest(BaseModel):
    is_activate: bool


async def _read_upload_with_limit(file: UploadFile) -> bytes:
    """流式分块读取上传文件，超过 10MB 立即返回 413 防止内存被打爆。"""
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="文件大小超过 10MB 限制")
        chunks.append(chunk)
    return b"".join(chunks)


# ==================== 1. 知识库文档管理（静态路由前置） ====================

@router.post("/knowledge/parse")
async def parse_knowledge_file(
    file: UploadFile = File(...),
    use_ai_summary: bool = Form(True),
    admin=Depends(require_admin),
):
    """第一步：解析上传文件并用正则抽取结构化元数据 + 可选 AI 摘要，供前端表单预填确认。"""
    raw_bytes = await _read_upload_with_limit(file)
    return await parse_uploaded_document(
        filename=file.filename or "untitled.txt",
        raw_bytes=raw_bytes,
        use_ai_summary=use_ai_summary,
    )


@router.post("/knowledge/ingest")
async def ingest_knowledge(
    req: KnowledgeIngestRequest,
    admin=Depends(require_admin),
):
    """第二步：确认元数据与正文后执行分块、PostgreSQL & ChromaDB 双写及 BM25 热刷新。"""
    return await ingest_knowledge_document(
        title=req.title,
        content=req.content,
        admin_user_id=admin["user_id"],
        source_filename=req.source_filename,
        case_number=req.case_number,
        court=req.court,
        case_type=req.case_type,
        judgment_date=req.judgment_date,
        summary=req.summary,
        laws=req.laws,
    )


@router.post("/knowledge/reindex")
async def reindex_knowledge(admin=Depends(require_admin)):
    """将 PostgreSQL 中全量文档按统一中文分块规则重建向量与 BM25 索引。"""
    return await reindex_all_knowledge()


@router.get("/knowledge")
async def list_knowledge(
    q: Optional[str] = Query(None, description="搜索标题/案号/文件名"),
    case_type: Optional[str] = Query(None, description="按案件类型筛选"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    admin=Depends(require_admin),
):
    qs = Case.all()
    if q and q.strip():
        kw = q.strip()
        qs = qs.filter(
            Q(title__icontains=kw)
            | Q(case_number__icontains=kw)
            | Q(court__icontains=kw)
            | Q(source_filename__icontains=kw)
        )
    if case_type and case_type.strip():
        qs = qs.filter(case_type=case_type.strip())

    total = await qs.count()
    rows = (
        await qs.order_by("-created_at", "id")
        .offset(offset)
        .limit(limit)
        .values(
            "id",
            "title",
            "case_number",
            "court",
            "case_type",
            "judgment_date",
            "summary",
            "laws",
            "source_filename",
            "chunk_count",
            "created_at",
        )
    )
    items = [
        {
            "id": str(r["id"]),
            "title": r["title"],
            "case_number": r["case_number"],
            "court": r["court"],
            "case_type": r["case_type"],
            "judgment_date": r["judgment_date"].isoformat() if r["judgment_date"] else None,
            "summary": (r["summary"] or "")[:160],
            "laws": r["laws"] or [],
            "source_filename": r["source_filename"],
            "chunk_count": r["chunk_count"] or 0,
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
        }
        for r in rows
    ]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.delete("/knowledge/{case_id}")
async def delete_knowledge(case_id: str, admin=Depends(require_admin)):
    return await delete_knowledge_document(case_id)


# ==================== 2. 系统用户管理 ====================

@router.get("/users")
async def list_users(
    q: Optional[str] = Query(None, description="按用户名/昵称/邮箱搜索"),
    is_activate: Optional[bool] = Query(None, description="按启用状态筛选"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    admin=Depends(require_admin),
):
    qs = User.all()
    if q and q.strip():
        kw = q.strip()
        qs = qs.filter(
            Q(username__icontains=kw)
            | Q(nickname__icontains=kw)
            | Q(email__icontains=kw)
        )
    if is_activate is not None:
        qs = qs.filter(is_activate=is_activate)

    total = await qs.count()
    rows = (
        await qs.order_by("-created_at")
        .offset(offset)
        .limit(limit)
        .values("id", "username", "nickname", "email", "role", "is_activate", "created_at")
    )
    users = [
        {
            "id": str(r["id"]),
            "username": r["username"],
            "nickname": r["nickname"],
            "email": r["email"],
            "role": r["role"] or "user",
            "is_activate": bool(r["is_activate"]),
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
        }
        for r in rows
    ]
    return {"users": users, "total": total, "limit": limit, "offset": offset}


@router.patch("/users/{user_id}/status")
async def update_user_status(
    user_id: str,
    req: UpdateUserStatusRequest,
    admin=Depends(require_admin),
):
    try:
        parsed_uuid = uuid.UUID(str(user_id))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=404, detail="用户不存在")

    if str(parsed_uuid) == str(admin["user_id"]) and not req.is_activate:
        raise HTTPException(status_code=400, detail="不能禁用当前登录的管理员账号")

    target = await User.get_or_none(id=parsed_uuid)
    if target is None:
        raise HTTPException(status_code=404, detail="用户不存在")

    target.is_activate = req.is_activate
    await target.save()
    return {
        "id": str(target.id),
        "username": target.username,
        "is_activate": bool(target.is_activate),
        "message": "已启用该账号" if target.is_activate else "已禁用该账号",
    }
