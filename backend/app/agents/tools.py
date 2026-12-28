"""
Agent 工具定义：把案例检索封装成 LLM 可调用的工具
"""
from contextvars import ContextVar
from typing import List, Dict, Optional
from langchain_core.tools import tool
from app.agents.retriever_agent import get_retrieval_agent

# 最近一次检索到的原始案例，供 QA Agent 提取引用来源（sources）。
#
# 两层设计，缺一不可：
# 1. ContextVar（而非模块级全局变量）：每个请求是独立的 asyncio 任务，各持有独立副本，
#    并发请求互不可见，A 请求的 reset/写入不会清掉或覆盖 B 请求正在用的结果。
# 2. 存「可变列表」而非直接存结果：langchain 执行工具时会 create_task 开子任务
#    （见 langchain_core/tools/base.py arun → coro_with_context），子任务里对
#    ContextVar 的 set 不会传播回父任务；但子任务拿到的列表是同一个对象，
#    原地修改对父任务可见。所以请求方 reset 时 set 一个新列表，工具往里原地写。
_cases_holder: ContextVar[Optional[List[Dict]]] = ContextVar("cases_holder", default=None)


def reset_last_cases():
    """清空当前请求的检索缓存，避免上一轮的案例串到本轮"""
    _cases_holder.set([])


def _record_cases(cases: List[Dict]) -> None:
    """工具侧写入：原地更新当前请求的 holder，保证跨子任务可见"""
    holder = _cases_holder.get()
    if holder is not None:
        holder[:] = cases


def get_last_cases() -> List[Dict]:
    """返回当前请求最近一次检索到的原始案例"""
    return list(_cases_holder.get() or [])


# 用 @tool 装饰器把函数变成 LLM 可调用的工具
# 函数的 docstring 就是工具的描述，LLM 靠这个判断什么时候调用
@tool
async def search_legal_cases(query: str) -> str:
    """
    搜索相关的法律案例。当用户的问题需要参考真实判例、
    具体法条适用或类似案件判决结果时使用此工具。

    Args:
        query: 搜索关键词，应是简洁的法律问题描述，
               例如"离婚财产分割"、"交通事故赔偿标准"、"劳动合同解除补偿"

    Returns:
        相关案例的文本，包含标题、案号、法院、裁判要旨和引用法条
    """
    agent = await get_retrieval_agent()
    cases = await agent.retrieve(query=query, top_k=3)
    _record_cases(cases)  # 记录本轮检索结果，供 QA 提取 sources

    if not cases:
        return "未找到相关案例。"

    # 把案例格式化成文本，作为工具返回值给 LLM 看（包含命中的正文分块摘录以支持长文档问答）
    formatted = []
    for i, case in enumerate(cases, 1):
        excerpt = (case.get('content') or '')[:500]
        formatted.append(
            f"【案例{i}】\n"
            f"标题：{case.get('title', '未知')}\n"
            f"案号：{case.get('case_number', '未知')}\n"
            f"法院：{case.get('court', '未知')}\n"
            f"裁判要旨：{case.get('summary', '未知')}\n"
            f"相关法条：{case.get('laws', '未知')}\n"
            f"相关片段：{excerpt}\n"
        )
    return "\n".join(formatted)
