"""
聊天 API 路由 — 支持流式响应，会话按用户隔离

对话记忆由 LangGraph 的 AsyncPostgresSaver（checkpoint）持久化，
按 session_id（= thread_id）跨轮次/跨进程恢复；
ChatMessageRecord 供侧边栏 UI。
"""
import uuid
import json
import logging
from fastapi import APIRouter, HTTPException, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional, List
from tortoise.exceptions import IntegrityError

from app.agents.workflow import workflow
from app.dependencies import get_current_user
from app.llm.checkpointer import get_checkpointer
from app.models.chat import ChatSession, ChatMessageRecord
from app.models.User import User

logger = logging.getLogger(__name__)
router=APIRouter()

class ChatRequest(BaseModel):
    """聊天请求"""
    message: str
    session_id: Optional[str] = None

class ChatResponse(BaseModel):
    """聊天响应"""
    response: str
    intent: str
    sources: List[dict]
    session_id: str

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
                           sources: Optional[List[dict]] = None) -> None:
    """
    把一轮对话写入 ChatMessageRecord，供侧边栏 UI 读取。
    引用来源一并保存：只放在前端内存里的话，刷新页面后「引用来源」就没了。
    """
    await ChatMessageRecord.create(chat_session=session, role="user", content=user_msg)
    await ChatMessageRecord.create(chat_session=session, role="assistant", content=assistant_msg,
                                   sources=sources or None)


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

    # 4. 用户当前发送的消息内容
    query = request.message

    # 5. 定义异步生成器函数 — 核心流式响应逻辑
    async def generate():
        full_text = ""  # 用于累积完整回复内容，最后写入数据库

        # 0. 先下发会话 ID：前端据此把后续多轮消息关联到同一会话、刷新侧边栏
        yield f"data: {json.dumps({'session_id': session_id}, ensure_ascii=False)}\n\n"

        try:
            # 6. 调用 LangGraph workflow 的 astream 方法，异步迭代每个输出块
            #    workflow.astream 会根据 query 和 thread_id 执行图，并逐步返回结果
            async for chunk in workflow.astream(query=query, thread_id=session_id):
                # stream_mode="custom" 产出逐 token（{'content': ...}）或重置信号（{'reset': True}）
                if not isinstance(chunk, dict):
                    continue
                content = chunk.get('content')
                if content:
                    full_text += content           # 累积完整回复
                    # 以 SSE（Server-Sent Events）格式推送数据：data: {...}\n\n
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
            await _record_messages(session, query, full_text, sources)

            # 11. 发送来源引用（如有）
            if sources:
                yield f"data: {json.dumps({'sources': sources}, ensure_ascii=False)}\n\n"

            # 12. 发送结束标记，通知前端流结束
            yield "data: [DONE]\n\n"

        except Exception as e:
            # 13. 异常处理：推送错误信息并结束流
            logging.exception("Stream error")
            yield f"data: {json.dumps({'content': f'抱歉，处理出错：{e}'}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

    # 14. 返回 StreamingResponse，media_type 为 text/event-stream，即 SSE 协议
    return StreamingResponse(generate(), media_type="text/event-stream")




'''---------获取当前用户会话列表-----------------------'''
'''---------将用户发送的第一条提问作为会话的标题--------------------------'''
@router.get('/sessions')
async def list_session(user=Depends(get_current_user)):

    user_obj=await _get_user_obj(user)
    sessions=await ChatSession.filter(user=user_obj).order_by('-created_at').limit(50)
    result=[]
    for s in sessions:
        first_msg=await ChatMessageRecord.filter(chat_session=s,role='user').order_by('created_at').first()
        result.append({
            'session_id':s.session_id,
            'title':first_msg.content[:30] if first_msg else '新对话',
            'created_at':s.created_at.isoformat() if s.created_at else None})
    return {'sessions':result}




async def _get_owned_session(session_id:str,user_info:dict)->ChatSession:
    session=await ChatSession.get_or_none(session_id=session_id)

    if session is None or str(session.user_id)!=user_info['user_id']:
                raise HTTPException(status_code=404,detail='会话不存在')
    return session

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
