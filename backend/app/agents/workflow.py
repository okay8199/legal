"""LangGraph 工作流编排 — 定义 Agent 之间的协作流程"""
from typing import TypedDict,Annotated
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import BaseMessage ,HumanMessage,AIMessage
from langgraph.graph.message import add_messages
from langgraph.config import get_stream_writer

from app.agents.intent_agent import IntentAgent
from app.agents.qa_agent import QAAgent, RESET_STREAM
from app.agents.document_agent import DocumentAgent
from app.agents.retriever_agent import RetrievalAgent, get_retrieval_agent
from app.agents.reflection_agent import ReflectionAgent
from app.llm.checkpointer import get_checkpointer


class AgentState(TypedDict):
    """Agent 状态定义"""
    query: str                    # 用户问题
    intent: str                   # 识别的意图
    context: list                 # 上下文信息
    retrieved_cases: list         # 检索到的案例
    document_type: str            # 文书类型
    document_params: dict         # 文书参数
    response: str                 # 最终响应
    sources: list                 # 来源引用
    messages: Annotated[list[BaseMessage],add_messages]                # 对话历史
    reflection_passed: bool       # 本轮质检是否通过
    reflection_feedback: str      # 质检失败时的改进意见
    reflection_count: int         # 已重新生成次数

class LegalMindWorkflow:
    """法律咨询 Agent 工作流"""

    # 质检不合格时最多重新生成次数，超过则接受当前答案，防止死循环
    MAX_REFLECTION_RETRIES = 2
    # 文书分支带入最近几轮对话：支持「把被告改成王五」这类基于上一份文书的多轮修改
    DIALOGUE_TURNS = 2

    def __init__(self):
        self.intent_agent = IntentAgent()
        self.qa_agent = QAAgent()
        self.document_agent = DocumentAgent()
        self.reflection_agent = ReflectionAgent()
        self.retrieval_agent = None  # 延迟初始化：RetrievalAgent.create() 是异步工厂
        # self.checkpointer = MemorySaver()
        self._graph=None
    
    def _build_graph(self, checkpointer=None) -> StateGraph:
        workflow = StateGraph(AgentState)

        # 添加节点
        workflow.add_node("intent_recognition", self._intent_node)
        workflow.add_node("case_retrieval", self._retrieval_node)
        workflow.add_node("qa_generation", self._qa_node)
        workflow.add_node("document_generation", self._document_node)
        workflow.add_node("reflection", self._reflection_node)
        workflow.add_node("final_output", self._output_node)

        # 设置入口
        workflow.set_entry_point("intent_recognition")
        # 意图识别后按意图类型路由
        workflow.add_conditional_edges("intent_recognition",self._router_by_intent,{
            "qa":"qa_generation",
            "search":"case_retrieval",
            "document":"document_generation"
        })
        # 检索后根据意图决定下一步
        workflow.add_conditional_edges("case_retrieval",self._route_after_retrieval,{
            "qa":"qa_generation",
            "search":"final_output",
        })
        # 生成后进入质检（反思）节点，质检不合格则回生成节点重试
        workflow.add_edge("qa_generation","reflection")
        workflow.add_edge("document_generation","reflection")
        workflow.add_conditional_edges("reflection",self._route_after_reflection,{
            "qa":"qa_generation",
            "document":"document_generation",
            "output":"final_output",
        })
        workflow.add_edge("final_output",END)

        # return workflow.compile(checkpointer=self.checkpointer)
        return workflow.compile(checkpointer=checkpointer or get_checkpointer())

    async def _intent_node(self,state:AgentState) ->dict:
        intent = await self.intent_agent.recognize(state.get("query"))
        update = {
            "intent":intent,
            "reflection_feedback":"",
            "reflection_count":0,
            # 回答与引用同样每轮清空：checkpoint 会跨轮保留 state，
            # 否则 search 分支会被上一轮的 response 挡住（_output_node 误判「已有回答」），
            # 把旧回答原样重复输出、检索结果不展示、sources 也是旧的
            "response":"",
            "sources":[],
        }
        # 文书意图：抽取文书类型与参数写入状态，
        # 否则 _document_node 永远拿到默认值「起诉状」，与用户要的文书类型不符
        if intent == "document":
            info = await self.document_agent.extract_document_info(
                state.get("query", ""), history=self._recent_dialogue(state)
            )
            update["document_type"] = info["document_type"]
            update["document_params"] = info["params"]
        # 每轮重置质检状态，避免 checkpoint 跨轮残留上一轮的反馈/计数
        return update

    @staticmethod
    def _recent_dialogue(state: AgentState) -> str:
        """当前问题之前的最近几轮对话（纯文本），供文书分支参考；不含本轮问题。

        messages 的最后一条就是本轮的用户提问，这里只取它之前的。
        """
        earlier = list(state.get('messages') or [])[:-1]
        lines = []
        for message in earlier[-LegalMindWorkflow.DIALOGUE_TURNS * 2:]:
            role = '用户' if getattr(message, 'type', '') == 'human' else '助手'
            content = message.content if isinstance(message.content, str) else str(message.content)
            lines.append(f'{role}：{content[:1500]}')   # 单条截断，上一份文书全文不必整段带入
        return "\n".join(lines)
    
    async def _retrieval_node(self,state:AgentState) ->dict:
        # 优先复用进程级共享 RetrievalAgent（支持在线入库 BM25 热刷新）；
        # 若测试显式预置了 self.retrieval_agent 则继续使用预置实例
        agent = self.retrieval_agent or await get_retrieval_agent()
        cases = await agent.retrieve(query=state.get("query"), top_k=5)
        return {"retrieved_cases": cases}
    
    async def _qa_node(self, state: AgentState) -> dict:
        """
        ReAct 模式问答：不再从外部传入 cases，
        由 QAAgent 内部自主决定是否调用检索工具。
        生成过程逐 token 推流；完整内容仍缓冲下来交给 reflection 节点质检。
        """
        messages = state['messages']
        feedback = state.get('reflection_feedback') or None
        writer = get_stream_writer()

        # 质检不合格重新生成时，先通知前端清空上一版答案，避免两版内容拼接
        if feedback:
            writer({"reset": True})

        full_text = ''
        async for chunk in self.qa_agent.stream_answer(messages, feedback=feedback):
            if chunk is RESET_STREAM:
                # 模型决定调用工具：刚才流出的只是过渡语（如「我先查一下案例」），
                # 通知前端清空，后端同步丢弃，避免它残留在回答开头或逐轮重复
                writer({"reset": True})
                full_text = ''
                continue
            content = chunk.content or ''
            full_text += content
            if content:
                writer({"content": content})

        return {
            "response": full_text,
            "sources": self.qa_agent.current_sources(),
        }

    
    async def _document_node(self, state: AgentState) -> dict:
        document_type = state.get("document_type", "起诉状")
        params = state.get("document_params", {})
        query = state["query"]
        references = None  # 文书生成暂未接入检索参考，留空
        feedback = state.get('reflection_feedback') or None
        writer = get_stream_writer()

        if feedback:
            writer({"reset": True})

        full_text = ""
        async for chunk in self.document_agent.astream_generate(
            document_type=document_type,
            params=params,
            query=query,
            references=references,
            feedback=feedback,
            history=self._recent_dialogue(state),
        ):
            content = chunk.content or ""
            full_text += content
            if content:
                writer({"content": content})
        return {
            "response": full_text,
            "sources": [],
        }

    @staticmethod
    def _format_cases(cases: list) -> str:
        """把检索到的案例整理成用户可读的 Markdown 列表（不带全文）。"""
        if not cases:
            return ("没有找到与这个问题相关的案例。"
                    "可以换个关键词，或者把情况描述得更具体一些再试。")
        lines = [f"为你找到 {len(cases)} 个相关案例："]
        for i, case in enumerate(cases, 1):
            lines.append("")
            lines.append(f"**{i}. {case.get('title') or '无标题案例'}**")
            for label, key in (("案号", "case_number"), ("法院", "court"), ("裁判日期", "judgment_date")):
                if case.get(key):
                    lines.append(f"- {label}：{case[key]}")
            if case.get('summary'):
                lines.append(f"- 裁判要旨：{case['summary']}")
            laws = case.get('laws')
            if laws:
                # laws 入库时是列表，也兼容个别来源存成字符串的情况
                law_text = "、".join(str(x) for x in laws) if isinstance(laws, (list, tuple)) else str(laws)
                lines.append(f"- 引用法条：{law_text}")
        return "\n".join(lines)

    async def _reflection_node(self, state: AgentState) -> dict:
        """质检（反思）节点：检查生成结果，决定通过 / 回生成节点重试"""
        verdict = await self.reflection_agent.check(
            query=state.get("query", ""),
            intent=state.get("intent", "qa"),
            response=state.get("response", ""),
        )
        if verdict.startswith("PASS"):
            return {"reflection_passed": True, "reflection_feedback": ""}

        # count = 已重新生成的次数；达到上限则接受当前答案，避免死循环
        count = state.get("reflection_count", 0)
        if count >= self.MAX_REFLECTION_RETRIES:
            return {"reflection_passed": True, "reflection_feedback": ""}
        return {
            "reflection_passed": False,
            "reflection_feedback": verdict,
            "reflection_count": count + 1,
        }

    async def _output_node(self,state:AgentState) ->dict:
        writer = get_stream_writer()

        if state.get("intent") == "search" and not state.get("response"):
            cases = state.get("retrieved_cases", [])
            # 整理成可读的列表再输出：直接推 JSON 给用户没法看，
            # 而案例全文写进对话历史还会撑爆下一轮的上下文
            text = self._format_cases(cases)
            writer({"content": text})  # 一次性输出检索结果
            return {
                "messages": [AIMessage(content=text)],
                "response": text,
                "sources": self.qa_agent._extract_sources(cases),
            }

        response = state.get("response", "")
        if response:
            # 内容已在生成节点（qa/document）逐 token 推流，这里只把最终回答写入对话历史
            return {"messages": [AIMessage(content=response)]}
        return {}

    def _router_by_intent(self,state:AgentState) ->str:
        intent = state["intent"]
        if intent == "document":
            return "document"
        elif intent == "search":
            return "search"
        return "qa"

    def _route_after_retrieval(self,state:AgentState) ->str:
        if state["intent"] =="search":
            return "search"
        else:
            return "qa"

    def _route_after_reflection(self,state:AgentState) ->str:
        """质检通过 → 输出；未通过 → 按意图回到对应生成节点重试"""
        if state.get("reflection_passed"):
            return "output"
        return state.get("intent", "qa")  # qa / document
    
    def get_graph(self):
        """懒加载编译图。首次调用时编译并缓存。"""
        if self._graph is None:
            self._graph = self._build_graph()
        return self._graph


    async def run(self,query:str,thread_id:str) ->dict:

        config = {"configurable":{"thread_id":thread_id}}
        init_stat ={
            "query":query,
            "messages": [HumanMessage(content=query)],
        }
        result = await self.get_graph().ainvoke(init_stat,config=config)
        return result

    async def astream(self,query:str,thread_id:str):
        config = {"configurable":{"thread_id":thread_id}}
        init_stat ={
            "query":query,
            "messages": [HumanMessage(content=query)],
        }
        # stream_mode="custom" 只产出 get_stream_writer() 写入的自定义值（即 QA 的逐 token）
        async for chunk in self.get_graph().astream(init_stat,
                                                    config=config,
                                                    stream_mode="custom"):
            yield chunk

workflow = LegalMindWorkflow()