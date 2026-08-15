"""
聊天 API 路由 — 支持流式响应，会话按用户隔离

对话记忆由 LangGraph 的 AsyncPostgresSaver（checkpoint）持久化，
按 session_id（= thread_id）跨轮次/跨进程恢复；
ChatMessageRecord 供侧边栏 UI。
"""
from turtle import title
import uuid
import json
import logging
from venv import create
from fastapi import APIRouter, HTTPException, Depends
from fastapi.encoders import isoformat
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional, List

from app.agents.workflow import workflow
from app.dependencies import get_current_user
from app.models.chat import ChatSession, ChatMessageRecord
from app.models.User import User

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

async def _ensure_session(session_id:str,user_obj:User)->ChatSession:
    '''确保会话存在并属于当前用户  不存在则创建'''
    session,_ =await ChatSession.get_or_create(session_id=session_id,
                                               user=user_obj)

    return session

async def _record_messages(session: ChatSession, user_msg: str, assistant_msg: str) -> None:
    """
    把一轮对话写入 ChatMessageRecord，供侧边栏 UI 读取
    """
    await ChatMessageRecord.create(chat_session=session, role="user", content=user_msg)
    await ChatMessageRecord.create(chat_session=session, role="assistant", content=assistant_msg)



@router.post('/send',response_model=ChatResponse)
async def send_message(request:ChatRequest,user=Depends(get_current_user)):
    '''发送消息 非流式'''
    user_obj=await _get_user_obj(user)
    session_id =request.session_id or str(uuid.uuid4())
    #判断当前会话有没有信息
    session =await _ensure_session(session_id,user_obj)

    user_message = request.message
    result=await workflow.run(user_message,thread_id=session_id)

    await _record_messages(session,user_message,result['response'])

    return ChatResponse(
        response=result['response'],
        intent=result.get('intent'),
        sources=result.get('sources'),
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
    
    # 3. 确保会话存在（如果不存在则创建，并关联当前用户）
    session = await _ensure_session(session_id, user_obj)
    
    # 4. 用户当前发送的消息内容
    query = request.message

    # 5. 定义异步生成器函数 — 核心流式响应逻辑
    async def generate():
        full_text = ""  # 用于累积完整回复内容，最后写入数据库

        try:
            # 6. 调用 LangGraph workflow 的 astream 方法，异步迭代每个输出块
            #    workflow.astream 会根据 query 和 thread_id 执行图，并逐步返回结果
            async for chunk, metadata in workflow.astream(query=query, thread_id=session_id):
                # metadata 中包含了当前执行到的节点信息
                node = metadata.get("langgraph_node") if metadata else None
                
                # 7. 只有当节点是 "qa"（问答生成节点）且内容不为空时，才向客户端推送
                if node == "qa" and chunk.content:
                    full_text += chunk.content           # 累积完整回复
                    # 以 SSE（Server-Sent Events）格式推送数据：data: {...}\n\n
                    yield f"data: {json.dumps({'content': chunk.content}, ensure_ascii=False)}\n\n"

            # 8. 获取图的最终状态（用于提取来源、兜底回复等）
            graph = workflow.get_graph()
            config = {"configurable": {"thread_id": session_id}}
            state = await graph.aget_state(config)   # 获取该会话的最新状态
            values = state.values or {}

            # 9. 兜底逻辑：如果 LLM 流式没有输出（例如 search/document 意图走的是工具路径），
            #    则使用最终状态中的 response 一次性输出
            if not full_text:
                fallback = values.get("response", "")
                if fallback:
                    full_text = fallback
                    yield f"data: {json.dumps({'content': fallback}, ensure_ascii=False)}\n\n"

            # 10. 将本轮用户消息和助手回复写入数据库表 ChatMessageRecord，供前端侧边栏 UI 读取
            await _record_messages(session, query, full_text)

            # 11. 发送来源引用（如有）
            sources = values.get("sources") or []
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
        last_msg=await ChatMessageRecord.filter(chat_session=s,role='user').order_by('-created_at').first()
        result.append({
            'session_id':s.session_id,
            'title':last_msg.content[:30] if last_msg else '新对话',
            'created_at':s.created_at.isoformat() if s.created_at else None}
        )
    return {'sessions':result}




async def _get_owned_session(session_id:str,user_info:dict)->ChatSession:
    session=await ChatSession.get_or_none(session_id=session_id)
        
    if session is None or str(session.user_id)!=user_info['user_id']:
                raise HTTPException(status_code=404,detail='会话不存在')
    return session


'''----------指定某一会话 显示该会话的所有信息-------------'''
@router.get('/sessions/{session_id}/messages')
async def get_session_messages(session_id:str,user=Depends(get_current_user),limit:int=10):
    session=_get_owned_session
    messages=await ChatMessageRecord.filter(chat_session=session).order_by('-created_at').limit(limit)
    return {
        'messages':[{'role':m.role,'content':m.content} for m in messages]
    }



'''----------------删除某一会话------------------'''
@router.delete('/sessions/{session_id}')
async def delete_session(session_id:str,user:User=Depends(get_current_user)):
    session=_get_owned_session
    '''删除会话'''
    await session.delete()
    return {'message':' Session deleted'}