"""
端到端测试：真实 Postgres checkpointer + 向量库 + 真实 LLM
跑通 qa / document 两条路径的「生成 → 反思质检 → 输出」完整循环。
前置：docker 的 postgres 已启动；backend/.env 配好 LLM_API_KEY。
"""
import os
import sys
import io
import asyncio

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Windows 上 psycopg 异步需要 SelectorEventLoop（与 main.py 一致）
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.llm.checkpointer import init_checkpointer, close_checkpointer
from app.rag.vector_store import init_vector_store
from app.agents.workflow import workflow


async def run_query(query: str, thread_id: str, label: str):
    print(f"\n{'='*60}\n[{label}] 问题: {query}")
    chunks = []
    async for chunk in workflow.astream(query=query, thread_id=thread_id):
        content = chunk.get('content') if isinstance(chunk, dict) else None
        if content:
            chunks.append(content)

    # 流式输出的总块数（先质检后输出：应只有 1 块，即一次性输出合格答案）
    print(f"[{label}] 流式输出块数: {len(chunks)}")

    graph = workflow.get_graph()
    state = await graph.aget_state({"configurable": {"thread_id": thread_id}})
    values = state.values or {}
    print(f"[{label}] 意图: {values.get('intent')}")
    print(f"[{label}] 重新生成次数: {values.get('reflection_count', 0)}")
    print(f"[{label}] 来源数: {len(values.get('sources') or [])}")
    resp = values.get('response', '')
    print(f"[{label}] 最终回答({len(resp)} 字):\n{resp[:400]}")
    return values


async def main():
    await init_checkpointer()
    await init_vector_store()
    try:
        # 1) 文书生成路径
        await run_query("帮我写一份关于借款纠纷的民事起诉状", "e2e_doc_1", "document")
        # 2) 问答路径
        await run_query("离婚时夫妻共同财产怎么分割", "e2e_qa_1", "qa")
    finally:
        await close_checkpointer()


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    asyncio.run(main())
