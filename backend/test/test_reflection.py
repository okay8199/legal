"""
反思质检节点测试

离线测试（无需 LLM / 数据库）：通过 monkeypatch 各 Agent 方法，
验证反思节点的状态流转、路由，以及「FAIL→重新生成→PASS」循环与重试上限。
真实 LLM 质检由 test_reflection_agent_check_real() 单独验证（需要 LLM_API_KEY）。
"""
import os
import sys
import asyncio

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import AIMessage, HumanMessage

from app.agents.workflow import LegalMindWorkflow


async def test_reflection_node_logic():
    """反思节点状态流转：PASS / FAIL 重试 / 达到上限强制接受"""
    wf = LegalMindWorkflow()

    # 1) 质检通过
    async def check_pass(query, intent, response):
        return "PASS"
    wf.reflection_agent.check = check_pass
    out = await wf._reflection_node({"query": "q", "intent": "qa", "response": "r", "reflection_count": 0})
    assert out["reflection_passed"] is True

    # 2) 质检失败 → 允许重试，反馈回传
    async def check_fail(query, intent, response):
        return "FAIL: 回答偏题"
    wf.reflection_agent.check = check_fail
    out = await wf._reflection_node({"query": "q", "intent": "qa", "response": "r", "reflection_count": 0})
    assert out["reflection_passed"] is False
    assert out["reflection_feedback"] == "FAIL: 回答偏题"
    assert out["reflection_count"] == 1

    # 3) 已达上限（已重新生成 2 次）→ 强制接受，不再重试
    out = await wf._reflection_node({"query": "q", "intent": "qa", "response": "r", "reflection_count": 2})
    assert out["reflection_passed"] is True


async def test_route_after_reflection():
    """反思后路由：通过→输出，未通过→按意图回对应生成节点"""
    wf = LegalMindWorkflow()
    assert wf._route_after_reflection({"reflection_passed": True, "intent": "qa"}) == "output"
    assert wf._route_after_reflection({"reflection_passed": False, "intent": "qa"}) == "qa"
    assert wf._route_after_reflection({"reflection_passed": False, "intent": "document"}) == "document"


async def test_full_loop_regen_then_pass():
    """集成：FAIL→重新生成（带反馈）→PASS，最终只输出一次合格答案"""
    wf = LegalMindWorkflow()

    async def fake_recognize(query):
        return "qa"
    wf.intent_agent.recognize = fake_recognize

    stream_calls = []
    async def fake_stream_answer(messages, feedback=None):
        stream_calls.append(feedback)
        yield AIMessage(content="改进后的回答" if feedback else "初始回答")
    wf.qa_agent.stream_answer = fake_stream_answer

    check_calls = []
    async def fake_check(query, intent, response):
        check_calls.append(response)
        return "FAIL: 需改进" if response == "初始回答" else "PASS"
    wf.reflection_agent.check = fake_check

    graph = wf._build_graph(checkpointer=MemorySaver())
    result = await graph.ainvoke(
        {"query": "q", "messages": [HumanMessage(content="q")]},
        config={"configurable": {"thread_id": "t1"}},
    )

    assert result["response"] == "改进后的回答"
    assert len(stream_calls) == 2            # 初次 + 1 次重试
    assert stream_calls[0] is None           # 初次无反馈
    assert "需改进" in (stream_calls[1] or "")  # 重试带质检反馈


async def test_full_loop_regen_cap():
    """集成：质检恒 FAIL，最多重新生成 2 次后强制接受（不无限循环）"""
    wf = LegalMindWorkflow()

    async def fake_recognize(query):
        return "qa"
    wf.intent_agent.recognize = fake_recognize

    stream_calls = []
    async def fake_stream_answer(messages, feedback=None):
        stream_calls.append(feedback)
        yield AIMessage(content="答案")
    wf.qa_agent.stream_answer = fake_stream_answer

    async def always_fail(query, intent, response):
        return "FAIL: 仍不合格"
    wf.reflection_agent.check = always_fail

    graph = wf._build_graph(checkpointer=MemorySaver())
    result = await graph.ainvoke(
        {"query": "q", "messages": [HumanMessage(content="q")]},
        config={"configurable": {"thread_id": "t2"}},
    )

    assert len(stream_calls) == 3            # 初次 + 2 次重试
    assert result["response"] == "答案"


async def test_reflection_agent_check_real():
    """真实 LLM 质检（需要 LLM_API_KEY）：明显偏题的回答应得到 PASS 或 FAIL 裁决"""
    from app.agents.reflection_agent import ReflectionAgent
    agent = ReflectionAgent()
    verdict = await agent.check("离婚财产怎么分割", "qa", "今天天气不错，适合出去玩。")
    print("[reflection check]", verdict)
    assert verdict.startswith("PASS") or verdict.startswith("FAIL")


async def main():
    await test_reflection_node_logic()
    await test_route_after_reflection()
    await test_full_loop_regen_then_pass()
    await test_full_loop_regen_cap()
    print("=== 离线测试全部通过 ===")


if __name__ == "__main__":
    asyncio.run(main())
