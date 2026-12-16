"""
代码审查发现问题的离线回归测试（无需 LLM API / 数据库）：
1. 问答 Agent：只截断历史对话，本轮工具往返完整保留——连续多轮工具调用后，
   用户当前的问题仍在输入里，且不会出现「没有上级请求」的工具结果
2. 问答 Agent：重复调用的提醒写进工具结果，不夹在工具请求与结果之间
3. 问答 Agent：工具调用前的过渡语用 RESET_STREAM 通知丢弃，不进入最终回答；
   预算耗尽后的兜底回答，输入里仍带着用户问题
4. 工作流：问答节点转发 reset 并丢弃过渡语；search 输出整理成可读列表，无结果时有明确提示
5. 文书分支：多轮修改时把最近几轮对话带给参数抽取和生成
6. 配置：密钥仍是示例值时拒绝启动；LLMClient.stream 是真正的异步生成器
"""
import os
import sys
import io
import json
import asyncio
import inspect

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.messages.content import ToolCallChunk
from langgraph.checkpoint.memory import MemorySaver

from app.agents.document_agent import DocumentAgent
from app.agents.qa_agent import QAAgent, RESET_STREAM
from app.agents.workflow import LegalMindWorkflow


# ---------- 测试用的脚本化假模型 ----------
class ScriptToolModel:
    """假的 llm_with_tools：按脚本回放 AI 消息（文字块 + 工具调用块），并记录每轮收到的输入"""

    def __init__(self, script):
        self.script = list(script)
        self.seen = []

    async def astream(self, messages, **kwargs):
        self.seen.append(list(messages))
        msg = self.script.pop(0) if self.script else AIMessage(content='（脚本已用完）')
        if msg.content:
            yield AIMessageChunk(content=msg.content)
        for i, tc in enumerate(msg.tool_calls):
            yield AIMessageChunk(content='', tool_call_chunks=[ToolCallChunk(
                index=i, name=tc['name'], args=json.dumps(tc['args'], ensure_ascii=False),
                id=tc['id'], type='tool_call_chunk')])


class PlainModel:
    """假的 llm（不绑工具）：只在降级兜底时被调用"""

    def __init__(self):
        self.seen = []

    async def astream(self, messages, **kwargs):
        self.seen.append(list(messages))
        yield AIMessageChunk(content='【无工具兜底回答】')


def tool_call(cid, query):
    return {'name': 'search_legal_cases', 'args': {'query': query}, 'id': cid, 'type': 'tool_call'}


def make_agent(script):
    qa = QAAgent()
    qa.llm_with_tools = ScriptToolModel(script)
    qa.llm = PlainModel()

    class FakeTool:
        async def ainvoke(self, args):
            return f'检索结果({args.get("query")})'
    qa.tools_map = {'search_legal_cases': FakeTool()}
    return qa


def orphan_tool_messages(messages):
    """找不到「父消息」的工具结果：前面没有带对应工具调用的 AI 消息"""
    orphans, pending = 0, set()
    for m in messages:
        if isinstance(m, AIMessage) and getattr(m, 'tool_calls', None):
            pending = {tc['id'] for tc in m.tool_calls}
        elif m.type == 'tool':
            if m.tool_call_id in pending:
                pending.discard(m.tool_call_id)
            else:
                orphans += 1
    return orphans


def has_question(messages, text='当前问题'):
    return any(isinstance(m, HumanMessage) and m.content == text for m in messages)


# ---------- 1. 截断规则 ----------
async def test_qa_window_keeps_question():
    history = []
    for i in range(6):     # 6 轮历史（12 条）+ 当前问题，足以把「最近 10 条」撑满
        history += [HumanMessage(content=f'历史提问{i}'), AIMessage(content=f'历史回答{i}')]
    history.append(HumanMessage(content='当前问题'))
    # 每轮并行发 3 个工具调用，连续 5 轮：旧实现到第 4 轮就会切坏
    script = [
        AIMessage(content='', tool_calls=[tool_call(f'r{r}a', f'关键词{r}-1'),
                                          tool_call(f'r{r}b', f'关键词{r}-2'),
                                          tool_call(f'r{r}c', f'关键词{r}-3')])
        for r in range(1, 6)
    ] + [AIMessage(content='最终回答')]

    qa = make_agent(script)
    async for _ in qa.stream_answer(history):
        pass

    assert len(qa.llm_with_tools.seen) == 6
    for i, seen in enumerate(qa.llm_with_tools.seen):
        assert has_question(seen), f'第{i + 1}轮输入里没有当前问题'
        assert orphan_tool_messages(seen) == 0, f'第{i + 1}轮输入里有失去上级请求的工具结果'
    # 历史只带最近 10 条，不会被工具往返挤掉
    assert len(qa.llm_with_tools.seen[0]) == 1 + qa.HISTORY_WINDOW


# ---------- 2. 重复调用的提醒位置 ----------
async def test_repeat_warning_not_between_call_and_result():
    qa = make_agent([
        AIMessage(content='', tool_calls=[tool_call('c1', '离婚财产分割')]),
        AIMessage(content='', tool_calls=[tool_call('c2', '离婚财产分割')]),   # 相同参数第二次
        AIMessage(content='最终回答'),
    ])
    async for _ in qa.stream_answer([HumanMessage(content='当前问题')]):
        pass

    third = qa.llm_with_tools.seen[2]
    warn_index = next(i for i, m in enumerate(third) if m.type == 'tool' and '[提示]' in m.content)
    previous = third[warn_index - 1]
    assert isinstance(previous, AIMessage) and previous.tool_calls, '工具结果前一条必须是它的工具请求'
    assert not any(m.type == 'system' and '重复调用' in m.content for m in third), \
        '提醒不应作为独立消息出现'


# ---------- 3. 过渡语与兜底 ----------
async def test_transitional_text_is_reset():
    # 短过渡语（通常就一句）：开头先攒着，随工具调用一起丢弃，页面上根本不会出现
    qa = make_agent([
        AIMessage(content='我先查询一下相关案例。', tool_calls=[tool_call('r1', '关键词1')]),
        AIMessage(content='真正的回答'),
    ])
    out = [chunk async for chunk in qa.stream_answer([HumanMessage(content='当前问题')])]
    assert out == [AIMessage(content='真正的回答')], out

    # 过渡语特别长、已经交付出去的情况：必须通知调用方清掉，不能留在回答里
    long_transitional = '我来逐步分析并检索相关资料。' * 8     # 超过一个交付单位
    qa = make_agent([
        AIMessage(content=long_transitional, tool_calls=[tool_call('r1', '关键词1')]),
        AIMessage(content='真正的回答'),
    ])
    out = [chunk async for chunk in qa.stream_answer([HumanMessage(content='当前问题')])]
    assert out[0].content == long_transitional
    assert out[1] is RESET_STREAM
    assert out[2].content == '真正的回答'


async def test_budget_exhausted_fallback_sees_question():
    qa = make_agent([
        AIMessage(content='我先查询一下相关案例。', tool_calls=[tool_call(f'r{r}', f'关键词{r}')])
        for r in range(QAAgent.MAX_TOOL_STEPS + 3)      # 一直调工具，直到预算耗尽
    ])
    out = [chunk async for chunk in qa.stream_answer([HumanMessage(content='当前问题')])]

    # 旧实现会把这句过渡语在页面上重复 8 次；现在一句都不出现，只剩兜底回答
    assert out == [AIMessage(content='【无工具兜底回答】')], out
    assert has_question(qa.llm.seen[0]), '兜底回答的输入里必须带着用户问题'
    assert orphan_tool_messages(qa.llm.seen[0]) == 0


# ---------- 4. 工作流 ----------
async def test_workflow_qa_node_resets_transitional_text():
    wf = LegalMindWorkflow()
    qa = make_agent([
        AIMessage(content='我先查询一下相关案例。', tool_calls=[tool_call('r1', '关键词1')]),
        AIMessage(content='真正的回答'),
    ])
    wf.qa_agent = qa

    async def fake_recognize(q):
        return 'qa'

    async def fake_check(query, intent, response):
        return 'PASS'
    wf.intent_agent.recognize = fake_recognize
    wf.reflection_agent.check = fake_check

    graph = wf._build_graph(checkpointer=MemorySaver())
    events = []
    async for chunk in graph.astream(
            {'query': '当前问题', 'messages': [HumanMessage(content='当前问题')]},
            config={'configurable': {'thread_id': 'review_qa_reset'}}, stream_mode='custom'):
        events.append(chunk)

    # 过渡语没有流到接口层；接口层只收到最终回答
    assert events == [{'content': '真正的回答'}], events
    state = await graph.aget_state({'configurable': {'thread_id': 'review_qa_reset'}})
    assert state.values['response'] == '真正的回答'    # 过渡语不入库


async def test_search_output_readable():
    format_cases = LegalMindWorkflow._format_cases
    cases = [
        {'id': 'c1', 'title': '离婚财产纠纷案', 'case_number': '(2023)1号', 'court': '朝阳法院',
         'judgment_date': '2023-06-15', 'summary': '裁判要旨', 'laws': ['民法典第1062条'],
         'content': 'FULL_TEXT_MARKER不应出现'},
        {'id': 'c2', 'title': '无案号的案例', 'case_number': None, 'court': None,
         'judgment_date': None, 'summary': None, 'laws': None, 'content': None},
    ]
    text = format_cases(cases)
    assert text.startswith('为你找到 2 个相关案例：'), text
    for expected in ('离婚财产纠纷案', '(2023)1号', '朝阳法院', '2023-06-15', '裁判要旨', '民法典第1062条'):
        assert expected in text, expected
    assert 'FULL_TEXT_MARKER' not in text
    assert 'None' not in text, '空字段不应被渲染成 None'

    empty = format_cases([])
    assert '没有找到' in empty, empty


# ---------- 5. 文书分支带对话上下文 ----------
async def test_document_gets_recent_dialogue():
    dialogue = LegalMindWorkflow._recent_dialogue({
        'messages': [HumanMessage(content='帮我写起诉状，原告张三'),
                     AIMessage(content='（第一版起诉状）'),
                     HumanMessage(content='把被告改成王五')]})
    assert dialogue == '用户：帮我写起诉状，原告张三\n助手：（第一版起诉状）', dialogue

    agent = DocumentAgent()
    prompt = agent.build_user_prompt('起诉状', {}, '把被告改成王五', None, '', None, dialogue)
    assert '把被告改成王五' in prompt and '原告张三' in prompt
    assert '最近的对话' not in agent.build_user_prompt('起诉状', {}, '写起诉状', None, '', None, '')

    # 意图节点把对话上下文传给参数抽取
    wf = LegalMindWorkflow()
    captured = {}

    async def fake_recognize(q):
        return 'document'

    async def fake_extract(q, history=None):
        captured['history'] = history
        return {'document_type': '起诉状', 'params': {}}
    wf.intent_agent.recognize = fake_recognize
    wf.document_agent.extract_document_info = fake_extract

    await wf._intent_node({'query': '把被告改成王五', 'messages': [
        HumanMessage(content='把被告改成王五')]})
    assert captured['history'] == ''      # 没有历史时不带
    await wf._intent_node({'query': '把被告改成王五', 'messages': [
        HumanMessage(content='帮我写起诉状，原告张三'), AIMessage(content='（第一版起诉状）'),
        HumanMessage(content='把被告改成王五')]})
    assert '原告张三' in captured['history'] and '把被告改成王五' not in captured['history']


# ---------- 6. 配置与遗留代码 ----------
def test_secret_key_guard():
    from app.config import Settings, assert_secret_key_configured

    def settings_with(**overrides):
        values = {'DEBUG': False, 'SECRET_KEY': 'change-me', 'LLM_API_KEY': 'sk-test'}
        values.update(overrides)
        return Settings(**values, _env_file=None)

    for bad in ({}, {'SECRET_KEY': 'secret-key'}, {'SECRET_KEY': ''}, {'SECRET_KEY': ' Change-Me '}):
        try:
            assert_secret_key_configured(settings_with(**bad))
        except RuntimeError as e:
            assert 'SECRET_KEY' in str(e)
        else:
            raise AssertionError(f'示例密钥应拒绝启动: {bad}')
    assert_secret_key_configured(settings_with(DEBUG=True))                     # 调试模式放开
    assert_secret_key_configured(settings_with(SECRET_KEY='f3c1d9d2e8b7a6051c4d3e2f1a0b9c8d'))


def test_llm_client_stream_is_async_generator():
    from app.llm.model_client import LLMClient
    assert inspect.isasyncgenfunction(LLMClient.stream)


async def main():
    await test_qa_window_keeps_question()
    print('[1/8] 问答：多轮工具调用后问题仍在输入里，工具请求与结果不被切断 ... OK')
    await test_repeat_warning_not_between_call_and_result()
    print('[2/8] 问答：重复调用的提醒写进工具结果 ... OK')
    await test_transitional_text_is_reset()
    print('[3/8] 问答：过渡语用 RESET_STREAM 通知丢弃 ... OK')
    await test_budget_exhausted_fallback_sees_question()
    print('[4/8] 问答：预算耗尽后的兜底回答能看到用户问题 ... OK')
    await test_workflow_qa_node_resets_transitional_text()
    print('[5/8] 工作流：问答节点丢弃过渡语，不入库 ... OK')
    await test_search_output_readable()
    print('[6/8] search 输出：可读列表 / 无结果提示 ... OK')
    await test_document_gets_recent_dialogue()
    print('[7/8] 文书：多轮修改时带上最近几轮对话 ... OK')
    test_secret_key_guard()
    test_llm_client_stream_is_async_generator()
    print('[8/8] 配置：示例密钥拒绝启动；LLMClient.stream 为异步生成器 ... OK')
    print('=== 代码审查问题回归测试全部通过 ===')


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    asyncio.run(main())
