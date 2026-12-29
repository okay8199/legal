"""
聊天 API 路由 — 支持流式响应，会话按用户隔离

对话记忆由 LangGraph 的 AsyncPostgresSaver（checkpoint）持久化，
按 session_id（= thread_id）跨轮次/跨进程恢复；
ChatMessageRecord 供侧边栏 UI。
"""
import asyncio
import uuid
import json
import logging
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Depends, Query, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import Optional, List
from tortoise.exceptions import IntegrityError

from app.agents.workflow import workflow
from app.dependencies import get_current_user
from app.llm.checkpointer import get_checkpointer
from app.llm.model_client import get_llm
from app.llm.prompts import FOLLOWUP_QUESTIONS_PROMPT
from app.models.chat import ChatSession, ChatMessageRecord
from app.models.User import User
from app.rag.document_parser import extract_text_from_bytes

logger = logging.getLogger(__name__)
router=APIRouter()

def _to_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    """Tortoise(use_tz=False) 写入的是无时区后缀的 UTC 时间，序列化时补 Z 避免前端按本地时区误偏 8 小时。"""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return f"{dt.isoformat()}Z"
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class ChatRequest(BaseModel):
    """聊天请求"""
    message: str
    session_id: Optional[str] = None
    style: Optional[str] = Field("plain", pattern="^(plain|pro)$")
    skip_clarify: Optional[bool] = False
    regenerate: Optional[bool] = False
    attachment_name: Optional[str] = Field(None, max_length=200)
    attachment_text: Optional[str] = Field(None, max_length=20000)


async def _generate_followups(query: str, answer: str) -> List[str]:
    """根据本轮问答生成 3 个接地气的下一步追问建议；超时或异常时静默降级。"""
    if not answer or len(answer.strip()) < 30:
        return []
    try:
        llm = get_llm()
        prompt = FOLLOWUP_QUESTIONS_PROMPT.format(
            query=(query or "")[:300],
            answer=answer[:900],
        )
        resp = await asyncio.wait_for(llm.ainvoke(prompt), timeout=8)
        raw = (getattr(resp, "content", None) or str(resp)).strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            if raw.startswith("json"):
                raw = raw[4:].strip()
        items = json.loads(raw)
        if isinstance(items, list):
            return [str(x).strip() for x in items if str(x).strip()][:3]
    except Exception as e:
        logger.debug("生成智能追问跳过: %s", e)
    return []


@router.post("/parse-attachment")
async def parse_chat_attachment(file: UploadFile = File(...), user=Depends(get_current_user)):
    """解析用户上传的合同/协议/借条文档（PDF/DOCX/TXT/MD），返回纯文本供当前咨询分析。"""
    raw = await file.read()
    try:
        text = extract_text_from_bytes(file.filename or "", raw)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # 控制上下文长度上限，防止超长合同撑爆模型窗口
    clipped = text[:12000]
    return {
        "filename": file.filename or "未命名文档",
        "text": clipped,
        "char_count": len(text),
        "truncated": len(text) > len(clipped),
    }

class ChatResponse(BaseModel):
    """聊天响应"""
    response: str
    intent: str
    sources: List[dict]
    session_id: str


class UpdateSessionRequest(BaseModel):
    """更新会话元信息（重命名 / 置顶 / 归档）"""
    title: Optional[str] = Field(None, max_length=120)
    is_pinned: Optional[bool] = None
    is_archived: Optional[bool] = None


class BatchSessionRequest(BaseModel):
    """批量操作会话（archive / unarchive / delete）"""
    session_ids: List[str] = Field(..., min_length=1, max_length=100)
    action: str = Field(..., pattern="^(archive|unarchive|delete)$")

async def _get_user_obj(user_info:dict)->User:
    '''根据get_current_user返回的user_info获取用户对象'''
    return await User.get(id=user_info['user_id'])

async def _check_session_owner(session_id:str,user_obj:User)->None:
    '''带 session_id 的请求先校验归属：会话已存在但不是当前用户的，按「不存在」处理。

    必须在跑工作流之前做——否则模型会带着别人的对话记忆作答。
    '''
    session=await ChatSession.get_or_none(session_id=session_id)
    if session is not None and session.user_id!=user_obj.id:
        raise HTTPException(status_code=404,detail='会话不存在')

async def _ensure_session(session_id:str,user_obj:User)->ChatSession:
    '''创建（或取回）当前用户的会话记录，只在一轮消息真正入库时调用。

    不能在回答开始前就建：首轮被中断或出错时，会留下一个没有任何消息的「新对话」。
    '''
    try:
        session,_ =await ChatSession.get_or_create(session_id=session_id,user=user_obj)
    except IntegrityError:
        # 并发的首次请求同时创建同一会话：唯一约束拦下后取回已建好的那条；
        # 取不回来说明这个 session_id 属于别的用户
        session=await ChatSession.get_or_none(session_id=session_id,user=user_obj)
        if session is None:
            raise HTTPException(status_code=404,detail='会话不存在')
    return session

async def _record_messages(session: ChatSession, user_msg: str, assistant_msg: str,
                           sources: Optional[List[dict]] = None, regenerate: bool = False) -> None:
    """
    把一轮对话写入 ChatMessageRecord，供侧边栏 UI 读取。
    引用来源一并保存：只放在前端内存里的话，刷新页面后「引用来源」就没了。
    regenerate=True 时原地覆盖该会话最后一条助手消息，不重复插入用户提问。
    """
    if regenerate:
        last_ai = await ChatMessageRecord.filter(
            chat_session=session, role="assistant"
        ).order_by("-created_at", "-id").first()
        if last_ai is not None:
            last_ai.content = assistant_msg
            last_ai.sources = sources or None
            await last_ai.save(update_fields=["content", "sources"])
        else:
            await ChatMessageRecord.create(chat_session=session, role="user", content=user_msg)
            await ChatMessageRecord.create(chat_session=session, role="assistant", content=assistant_msg,
                                           sources=sources or None)
    else:
        await ChatMessageRecord.create(chat_session=session, role="user", content=user_msg)
        await ChatMessageRecord.create(chat_session=session, role="assistant", content=assistant_msg,
                                       sources=sources or None)
    # 刷新会话最后活跃时间（与 Tortoise use_tz=False 一致使用 naive UTC）
    session.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await session.save(update_fields=["updated_at"])


@router.post('/send',response_model=ChatResponse)
async def send_message(request:ChatRequest,user=Depends(get_current_user)):
    '''发送消息 非流式'''
    user_obj=await _get_user_obj(user)
    session_id =request.session_id or str(uuid.uuid4())
    await _check_session_owner(session_id,user_obj)

    user_message = request.message
    result=await workflow.run(user_message,thread_id=session_id)

    session =await _ensure_session(session_id,user_obj)
    sources=result.get('sources') or []
    await _record_messages(session,user_message,result['response'],sources)

    return ChatResponse(
        response=result['response'],
        intent=result.get('intent'),
        sources=sources,
        session_id=session_id,
    )


@router.post("/stream")
async def stream_message(request: ChatRequest, user=Depends(get_current_user)):
    """
    发送消息（流式响应）
    """
    # 1. 获取当前用户对象（从依赖注入的 user 信息中查询数据库）
    user_obj = await _get_user_obj(user)

    # 2. 会话管理：如果请求带了 session_id 就用它，否则生成一个 UUID 作为新会话 ID
    session_id = request.session_id or str(uuid.uuid4())

    # 3. 会话已存在时必须是当前用户的；要在开始输出流之前校验，才能返回规范的 404
    await _check_session_owner(session_id, user_obj)

    # 4. 用户当前发送的消息内容（若带合同/文档附件，拼接文档上下文送给模型，入库保留简洁版）
    raw_query = request.message.strip()
    style = request.style or "plain"
    has_attachment = bool(request.attachment_text and request.attachment_text.strip())
    skip_clarify = bool(request.skip_clarify) or has_attachment
    if has_attachment:
        doc_name = request.attachment_name or "上传文档"
        query_for_llm = (
            f"【用户上传的文档：{doc_name}】\n"
            f"{request.attachment_text.strip()[:12000]}\n\n"
            f"【用户诉求】\n{raw_query or '请帮我排查这份文档中的潜在法律风险、霸王条款，并给出通俗修改建议。'}"
        )
        display_query = f"{raw_query or '请帮我审查这份文档的风险条款'}（已附文档：{doc_name}）"
    else:
        query_for_llm = raw_query
        display_query = raw_query

    # 5. 定义异步生成器函数 — 核心流式响应逻辑
    async def generate():
        full_text = ""  # 用于累积完整回复内容，最后写入数据库
        emitted_clarify = False

        # 0. 先下发会话 ID：前端据此把后续多轮消息关联到同一会话、刷新侧边栏
        yield f"data: {json.dumps({'session_id': session_id}, ensure_ascii=False)}\n\n"

        try:
            # 6. 调用 LangGraph workflow 的 astream 方法，异步迭代每个输出块
            async for chunk in workflow.astream(
                query=query_for_llm,
                thread_id=session_id,
                style=style,
                skip_clarify=skip_clarify,
            ):
                if not isinstance(chunk, dict):
                    continue
                if "step" in chunk:
                    yield f"data: {json.dumps({'step': chunk['step']}, ensure_ascii=False)}\n\n"
                    continue
                if "clarify" in chunk:
                    emitted_clarify = True
                    yield f"data: {json.dumps({'clarify': chunk['clarify']}, ensure_ascii=False)}\n\n"
                    continue
                if "sources" in chunk and chunk["sources"]:
                    yield f"data: {json.dumps({'sources': chunk['sources']}, ensure_ascii=False)}\n\n"
                    continue
                content = chunk.get('content')
                if content:
                    full_text += content           # 累积完整回复
                    yield f"data: {json.dumps({'content': content}, ensure_ascii=False)}\n\n"
                elif chunk.get('reset'):
                    # 质检重生成 / 模型转去调用工具：丢弃已累积的内容（过渡语、废弃稿不入库），
                    # 并通知前端清空
                    full_text = ""
                    yield f"data: {json.dumps({'reset': True}, ensure_ascii=False)}\n\n"

            # 8. 获取图的最终状态（用于提取来源、兜底回复等）
            graph = workflow.get_graph()
            config = {"configurable": {"thread_id": session_id}}
            state = await graph.aget_state(config)   # 获取该会话的最新状态
            values = state.values or {}

            # 9. 兜底逻辑：如果 LLM 流式没有输出（例如 search 意图走的是工具路径），
            #    则使用最终状态中的 response 一次性输出
            if not full_text:
                fallback = values.get("response", "")
                if fallback:
                    full_text = fallback
                    yield f"data: {json.dumps({'content': fallback}, ensure_ascii=False)}\n\n"

            sources = values.get("sources") or []

            # 10. 一轮结束后才建会话记录并写入消息（ChatMessageRecord），供前端侧边栏 UI 读取。
            #     被中断或出错的请求不会执行到这里，也就不会留下空会话
            session = await _ensure_session(session_id, user_obj)
            await _record_messages(
                session, display_query, full_text, sources, regenerate=bool(request.regenerate)
            )

            # 11. 发送来源引用（如有）
            if sources:
                yield f"data: {json.dumps({'sources': sources}, ensure_ascii=False)}\n\n"

            # 12. 正常回答结束后生成 3 个智能追问（动态反问卡片轮次不生成追问）
            if not emitted_clarify and full_text:
                followups = await _generate_followups(display_query, full_text)
                if followups:
                    yield f"data: {json.dumps({'followups': followups}, ensure_ascii=False)}\n\n"

            # 13. 发送结束标记，通知前端流结束
            yield "data: [DONE]\n\n"

        except Exception as e:
            # 13. 异常处理：推送错误信息并结束流
            logging.exception("Stream error")
            yield f"data: {json.dumps({'content': f'抱歉，处理出错：{e}'}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

    # 14. 返回 StreamingResponse，media_type 为 text/event-stream，禁用中间层缓冲确保逐 token 实时推送
    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )




'''---------获取当前用户会话列表-----------------------'''
'''---------优先展示自定义标题，否则取用户第一条提问作为标题--------------------------'''
@router.get('/sessions')
async def list_session(
    archived: Optional[bool] = Query(None, description='可选：按是否归档过滤'),
    user=Depends(get_current_user),
):
    user_obj = await _get_user_obj(user)
    qs = ChatSession.filter(user=user_obj)
    if archived is not None:
        qs = qs.filter(is_archived=archived)
    sessions = await qs.order_by('-is_pinned', '-updated_at', '-created_at').limit(200)
    result = []
    for s in sessions:
        title = (s.title or '').strip()
        if not title:
            first_msg = await ChatMessageRecord.filter(chat_session=s, role='user').order_by('created_at').first()
            title = first_msg.content[:30] if first_msg else '新对话'
        last_time = s.updated_at or s.created_at
        result.append({
            'session_id': s.session_id,
            'title': title,
            'is_pinned': bool(s.is_pinned),
            'is_archived': bool(s.is_archived),
            'created_at': _to_utc_iso(s.created_at),
            'updated_at': _to_utc_iso(last_time),
        })
    return {'sessions': result}


async def _get_owned_session(session_id:str,user_info:dict)->ChatSession:
    session=await ChatSession.get_or_none(session_id=session_id)

    if session is None or str(session.user_id)!=user_info['user_id']:
                raise HTTPException(status_code=404,detail='会话不存在')
    return session


'''---------批量操作会话（静态路由必须位于 {session_id} 动态路由之前）---------'''
@router.post('/sessions/batch')
async def batch_sessions(req: BatchSessionRequest, user=Depends(get_current_user)):
    owned = await ChatSession.filter(
        user_id=user['user_id'],
        session_id__in=req.session_ids,
    )
    if not owned:
        return {'affected': 0, 'action': req.action}

    if req.action == 'archive':
        for s in owned:
            s.is_archived = True
            s.is_pinned = False
            await s.save(update_fields=['is_archived', 'is_pinned'])
        return {'affected': len(owned), 'action': 'archive'}

    if req.action == 'unarchive':
        for s in owned:
            s.is_archived = False
            await s.save(update_fields=['is_archived'])
        return {'affected': len(owned), 'action': 'unarchive'}

    # 安全约束：未归档会话不允许批量删除，必须先归档
    if any(not s.is_archived for s in owned):
        raise HTTPException(status_code=400, detail='未归档的会话不能批量删除，请先归档')

    for s in owned:
        try:
            await get_checkpointer().adelete_thread(s.session_id)
        except Exception:
            logger.exception("批量删除会话的对话记忆失败: %s", s.session_id)
        await s.delete()
    return {'affected': len(owned), 'action': 'delete'}


'''---------更新单个会话（重命名 / 置顶 / 归档）---------'''
@router.patch('/sessions/{session_id}')
async def update_session(session_id: str, req: UpdateSessionRequest, user=Depends(get_current_user)):
    session = await _get_owned_session(session_id, user)
    update_fields = []

    if req.title is not None:
        clean_title = req.title.strip()
        if not clean_title:
            raise HTTPException(status_code=400, detail='会话标题不能为空')
        session.title = clean_title
        update_fields.append('title')

    if req.is_archived is not None:
        session.is_archived = req.is_archived
        update_fields.append('is_archived')
        if req.is_archived and session.is_pinned:
            session.is_pinned = False
            update_fields.append('is_pinned')

    if req.is_pinned is not None:
        if req.is_pinned and session.is_archived:
            raise HTTPException(status_code=400, detail='已归档会话无法置顶')
        session.is_pinned = req.is_pinned
        if 'is_pinned' not in update_fields:
            update_fields.append('is_pinned')

    if update_fields:
        await session.save(update_fields=update_fields)

    title = (session.title or '').strip()
    if not title:
        first_msg = await ChatMessageRecord.filter(chat_session=session, role='user').order_by('created_at').first()
        title = first_msg.content[:30] if first_msg else '新对话'
    last_time = session.updated_at or session.created_at
    return {
        'session_id': session.session_id,
        'title': title,
        'is_pinned': bool(session.is_pinned),
        'is_archived': bool(session.is_archived),
        'created_at': _to_utc_iso(session.created_at),
        'updated_at': _to_utc_iso(last_time),
    }

'''----------指定某一会话 显示该会话的所有信息-------------'''
@router.get('/sessions/{session_id}/messages')
async def get_session_messages(session_id:str,user=Depends(get_current_user),
                               limit:int=Query(10,ge=1,le=200)):
    session=await _get_owned_session(session_id,user)
    messages=await ChatMessageRecord.filter(chat_session=session).order_by('-created_at').limit(limit)
    messages=list(reversed(messages))  # 取最新 limit 条后按时间正序返回，便于前端自上而下展示
    return {
        'messages':[
            {'role':m.role,'content':m.content,'sources':m.sources or []}
            for m in messages
        ]
    }



'''----------------删除某一会话------------------
会话记录和对话记忆（checkpoint）要一起删：只删前者的话，
同一个 session_id 日后再被用到时，模型仍「记得」这段已删除的对话。'''
@router.delete('/sessions/{session_id}')
async def delete_session(session_id:str,user=Depends(get_current_user)):
    session=await _get_owned_session(session_id,user)

    try:
        await get_checkpointer().adelete_thread(session_id)
    except Exception:
        # 记忆删除失败不拦着用户删会话，但要留下日志便于排查
        logger.exception("删除会话的对话记忆失败: %s", session_id)

    await session.delete()
    return {'message':' Session deleted'}
