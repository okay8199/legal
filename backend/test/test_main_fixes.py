"""
主流程 bug 修复的离线回归测试（无需 LLM API / 数据库）：
1. 文书 prompt 花括号：用户输入含 {xx} 不再被当作模板变量（document_agent）
2. 非流式文书接口：chain.ainvoke({}) 正常返回（document_agent.generate）
3. 文书类型/参数抽取：意图节点把 document_type / document_params 写入状态并传给生成节点
4. search 意图输出：案例摘要化，全文不再写进对话历史
5. 流式接口 reset 信号：后端 full_text 清零、SSE 正确转发（chat.py）
"""
import os
import sys
import io
import asyncio

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver

from app.agents.document_agent import DocumentAgent
from app.agents.workflow import LegalMindWorkflow


# ---------- 修复 1/2：文书生成，输入含花括号 ----------
async def test_document_generate_braces():
    agent = DocumentAgent()
    agent.llm = FakeListChatModel(responses=['此致\n某某法院'])
    result = await agent.generate(
        document_type='起诉状',
        params={'甲方': '张三公司'},
        query='被告欠我货款 {甲方: 张三公司}，请生成起诉状',  # 花括号曾触发 KeyError
        references=None,
    )
    assert '此致' in result['content'], result['content']


async def test_document_astream_braces():
    agent = DocumentAgent()
    agent.llm = FakeListChatModel(responses=['答辩状正文'])
    text = ''
    async for chunk in agent.astream_generate(
        document_type='答辩状', params={}, query='需求含 {花括号}', references=None,
    ):
        text += chunk.content or ''
    assert text == '答辩状正文', text


# ---------- 修复 3：文书类型/参数抽取 ----------
async def test_extract_document_info():
    agent = DocumentAgent()
    agent.llm = FakeListChatModel(responses=[
        '{"document_type": "答辩状", "params": {"被告": "李四"}}',      # 正常 JSON
        '```json\n{"document_type": "合同", "params": {}}\n```',        # 代码围栏包裹
        '{"document_type": "民事上诉状", "params": {}}',                # 带前缀的类型名
        '{"document_type": "civil_complaint", "params": {}}',           # 英文 key
        '我不知道怎么抽取',                                              # 解析失败 -> 默认值
    ])
    info = await agent.extract_document_info('帮我对李四的欠款写一份答辩状')
    assert info == {'document_type': '答辩状', 'params': {'被告': '李四'}}, info
    info = await agent.extract_document_info('生成租房合同')
    assert info['document_type'] == '合同', info
    info = await agent.extract_document_info('写一份上诉状')
    assert info['document_type'] == '上诉状', info
    info = await agent.extract_document_info('写一份起诉状')
    assert info['document_type'] == '起诉状', info
    info = await agent.extract_document_info('随便')
    assert info == {'document_type': '起诉状', 'params': {}}, info


async def test_intent_node_writes_document_fields():
    wf = LegalMindWorkflow()

    async def fake_recognize(q):
        return 'document'
    async def fake_extract(q):
        return {'document_type': '答辩状', 'params': {'被告': '李四'}}
    wf.intent_agent.recognize = fake_recognize
    wf.document_agent.extract_document_info = fake_extract

    out = await wf._intent_node({'query': '帮我写答辩状'})
    assert out['intent'] == 'document'
    assert out['document_type'] == '答辩状'
    assert out['document_params'] == {'被告': '李四'}
    assert out['reflection_count'] == 0

    # qa 意图不应触发抽取，也不应带 document 字段
    async def fake_recognize_qa(q):
        return 'qa'
    wf.intent_agent.recognize = fake_recognize_qa
    called = {'n': 0}
    async def failing_extract(q):
        called['n'] += 1
        raise AssertionError('qa 意图不应调用抽取')
    wf.document_agent.extract_document_info = failing_extract
    out = await wf._intent_node({'query': '离婚财产怎么分割'})
    assert 'document_type' not in out and called['n'] == 0


async def test_document_flow_uses_extracted_type():
    """图级集成：document 意图 -> 抽取类型 -> 生成节点拿到正确类型"""
    wf = LegalMindWorkflow()

    async def fake_recognize(q):
        return 'document'
    async def fake_extract(q):
        return {'document_type': '答辩状', 'params': {'被告': '李四'}}
    wf.intent_agent.recognize = fake_recognize
    wf.document_agent.extract_document_info = fake_extract

    seen = {}
    async def fake_astream_generate(document_type, params, query, references=None, feedback=None):
        seen['document_type'] = document_type
        seen['params'] = params
        yield AIMessage(content='答辩状正文')
    wf.document_agent.astream_generate = fake_astream_generate

    async def fake_check(query, intent, response):
        return 'PASS'
    wf.reflection_agent.check = fake_check

    graph = wf._build_graph(checkpointer=MemorySaver())
    result = await graph.ainvoke(
        {'query': '帮李四写答辩状', 'messages': [HumanMessage(content='帮李四写答辩状')]},
        config={'configurable': {'thread_id': 'fix_doc_1'}},
    )
    assert seen['document_type'] == '答辩状', seen
    assert seen['params'] == {'被告': '李四'}, seen
    assert result['response'] == '答辩状正文'


# ---------- 修复 4：search 意图输出摘要化 ----------
async def test_search_output_compact():
    wf = LegalMindWorkflow()

    class FakeRetrieval:
        async def retrieve(self, query, top_k=5, filters=None):
            return [{
                'id': 'c1', 'title': '离婚财产纠纷案', 'case_number': '(2023)1号',
                'court': '朝阳法院', 'judgment_date': '2023-06-15',
                'summary': '裁判要旨', 'laws': ['民法典'],
                'content': 'FULL_TEXT_MARKER不应出现在输出与历史中',
            }]
    wf.retrieval_agent = FakeRetrieval()  # 预置，跳过向量库初始化

    async def fake_recognize(q):
        return 'search'
    wf.intent_agent.recognize = fake_recognize

    graph = wf._build_graph(checkpointer=MemorySaver())
    result = await graph.ainvoke(
        {'query': '找离婚案例', 'messages': [HumanMessage(content='找离婚案例')]},
        config={'configurable': {'thread_id': 'fix_search_1'}},
    )
    ai_text = '\n'.join(
        m.content for m in result['messages'] if getattr(m, 'type', '') == 'ai'
    )
    assert 'FULL_TEXT_MARKER' not in ai_text, '案例全文不应写进对话历史'
    assert '离婚财产纠纷案' in ai_text, '摘要字段应保留'
    assert 'FULL_TEXT_MARKER' not in result['response']


# ---------- 修复 5：流式接口 reset 时清空累积内容 ----------
async def test_chat_stream_reset_clears_text():
    import app.api.chat as chat_module

    captured = {}

    async def fake_get_user(user_info):
        return None
    async def fake_ensure(session_id, user_obj):
        return object()
    async def fake_record(session, user_msg, assistant_msg):
        captured['assistant'] = assistant_msg

    class FakeState:
        values = {}
    class FakeGraph:
        async def aget_state(self, config):
            return FakeState()
    class FakeWF:
        def get_graph(self):
            return FakeGraph()
        async def astream(self, query, thread_id):
            yield {'reset': True}     # 质检重生成：前端/入库都应清掉第一版
            yield {'content': '第一版'}
            yield {'reset': True}
            yield {'content': '第二版'}

    orig = (chat_module.workflow, chat_module._get_user_obj,
            chat_module._ensure_session, chat_module._record_messages)
    chat_module.workflow = FakeWF()
    chat_module._get_user_obj = fake_get_user
    chat_module._ensure_session = fake_ensure
    chat_module._record_messages = fake_record
    try:
        req = chat_module.ChatRequest(message='q', session_id='s1')
        resp = await chat_module.stream_message(req, user={'user_id': 'u1'})
        events = []
        async for chunk in resp.body_iterator:
            events.append(chunk if isinstance(chunk, str) else chunk.decode())
    finally:
        (chat_module.workflow, chat_module._get_user_obj,
         chat_module._ensure_session, chat_module._record_messages) = orig

    assert captured['assistant'] == '第二版', captured  # 入库不含废弃稿
    assert captured['assistant'] != '第一版第二版'
    assert any('"reset": true' in e for e in events), 'reset 事件应转发给前端'


async def main():
    await test_document_generate_braces()
    print('[1/7] 文书生成：花括号输入不再报错 ... OK')
    await test_document_astream_braces()
    print('[2/7] 文书流式生成：花括号输入 ... OK')
    await test_extract_document_info()
    print('[3/7] 文书类型/参数抽取（JSON/围栏/前缀/英文key/兜底） ... OK')
    await test_intent_node_writes_document_fields()
    print('[4/7] 意图节点写入 document_type/params，qa 意图不触发 ... OK')
    await test_document_flow_uses_extracted_type()
    print('[5/7] 图级集成：生成节点拿到抽取后的文书类型 ... OK')
    await test_search_output_compact()
    print('[6/7] search 意图：全文不入对话历史/响应 ... OK')
    await test_chat_stream_reset_clears_text()
    print('[7/7] 流式接口 reset：full_text 清零、SSE 转发 ... OK')
    print('=== 主流程修复回归测试全部通过 ===')


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    asyncio.run(main())
