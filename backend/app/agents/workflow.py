"""LangGraph 工作流编排 — 定义 Agent 之间的协作流程"""
import json
from typing import TypedDict,Annotated
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import BaseMessage ,HumanMessage,AIMessage
from langgraph.graph.message import add_messages
from langgraph.config import get_stream_writer

from app.agents.intent_agent import IntentAgent
from app.agents.qa_agent import QAAgent
from app.agents.document_agent import DocumentAgent
from app.agents.retriever_agent import RetrievalAgent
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

class LegalMindWorkflow:
    """法律咨询 Agent 工作流"""

    def __init__(self):
        self.intent_agent = IntentAgent()
        self.qa_agent = QAAgent()
        self.document_agent = DocumentAgent()
        self.retrieval_agent = None  # 延迟初始化：RetrievalAgent.create() 是异步工厂
        # self.checkpointer = MemorySaver()
        self._graph=None
    
    def _build_graph(self) -> StateGraph:
        workflow = StateGraph(AgentState)

        # 添加节点
        workflow.add_node("intent_recognition", self._intent_node)
        workflow.add_node("case_retrieval", self._retrieval_node)
        workflow.add_node("qa_generation", self._qa_node)
        workflow.add_node("document_generation", self._document_node)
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
        workflow.add_edge("qa_generation","final_output")
        workflow.add_edge("document_generation","final_output")
        workflow.add_edge("final_output",END)

        # return workflow.compile(checkpointer=self.checkpointer)
        return workflow.compile(checkpointer=get_checkpointer())

    async def _intent_node(self,state:AgentState) ->dict:
        intent = await self.intent_agent.recognize(state.get("query"))
        return {"intent":intent}
    
    async def _retrieval_node(self,state:AgentState) ->dict:
        if self.retrieval_agent is None:
            self.retrieval_agent = await RetrievalAgent.create()
        cases = await self.retrieval_agent.retrieve(query=state.get("query"),top_k=5)
        return {"retrieved_cases":cases}
    
    async def _qa_node(self, state: AgentState) -> dict:
        """
        ReAct 模式问答：不再从外部传入 cases，
        由 QAAgent 内部自主决定是否调用检索工具
        """
        messages = state['messages']
        writer = get_stream_writer()

        full_text = ''
        async for chunk in self.qa_agent.stream_answer(messages):
            content = chunk.content or ''
            full_text += content
            writer({'content': content})  # 逐 token 写流

        return {
            "response": full_text,
            "messages": [AIMessage(content=full_text)],
            "sources": self.qa_agent.current_sources(),
        }

    
    async def _document_node(self, state: AgentState) -> dict:
        writer = get_stream_writer()
        document_type = state.get("document_type", "起诉状")
        params = state.get("document_params", {})
        query = state["query"]
        references = None  # 文书生成暂未接入检索参考，留空

        full_text = ""
        async for chunk in self.document_agent.astream_generate(
            document_type=document_type,
            params=params,
            query=query,
            references=references
        ):
            content = chunk.content or ""
            full_text += content
            writer({"content": content})  # 逐 token 写流，供 stream_mode="custom" 消费
        return {
            "response": full_text,
            "sources": [],
            "messages": [AIMessage(content=full_text)],
        }

    async def _output_node(self,state:AgentState) ->dict:

        if state.get("intent") == "search" and not state.get("response"):
            cases = state.get("retrieved_cases", [])
            text = json.dumps(cases, ensure_ascii=False, indent=2)
            return {
                "messages": [AIMessage(content=text)],
                "response": text,
                "sources": self.qa_agent._extract_sources(cases),
            }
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