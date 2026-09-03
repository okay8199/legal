"""
Agent 工具定义：把案例检索封装成 LLM 可调用的工具
"""
from typing import List, Dict
from langchain_core.tools import tool
from app.agents.retriever_agent import RetrievalAgent

_retrieval_agent = None
# 最近一次检索到的原始案例，供 QA Agent 提取引用来源（sources）
_last_cases: List[Dict] = []


async def _get_retrieval_agent():
    """延迟初始化检索 Agent（因为是异步工厂）"""
    global _retrieval_agent
    if _retrieval_agent is None:
        _retrieval_agent = await RetrievalAgent.create()
    return _retrieval_agent


def reset_last_cases():
    """清空检索缓存，避免上一轮的案例串到本轮"""
    global _last_cases
    _last_cases = []


def get_last_cases() -> List[Dict]:
    """返回最近一次检索到的原始案例"""
    return _last_cases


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
    global _last_cases
    agent = await _get_retrieval_agent()
    cases = await agent.retrieve(query=query, top_k=3)
    _last_cases = cases  # 记录本轮检索结果，供 QA 提取 sources

    if not cases:
        return "未找到相关案例。"

    # 把案例格式化成文本，作为工具返回值给 LLM 看
    formatted = []
    for i, case in enumerate(cases, 1):
        formatted.append(
            f"【案例{i}】\n"
            f"标题：{case.get('title', '未知')}\n"
            f"案号：{case.get('case_number', '未知')}\n"
            f"法院：{case.get('court', '未知')}\n"
            f"裁判要旨：{case.get('summary', '未知')}\n"
            f"相关法条：{case.get('laws', '未知')}\n"
        )
    return "\n".join(formatted)
