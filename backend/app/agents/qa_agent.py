"""
法律问答 Agent — 基于检索到的案例回答法律问题（生产化版本）

相对原版的增强点：
1. 预算制：步数上限 / 连续失败阈值 / 单次工具超时，替代写死的 3 轮
2. 重复调用检测：同一工具+相同参数计数 >=2 时回灌警告，让模型自我纠偏
3. 工具名白名单 + 执行 try/except + 单次墙钟超时
4. 失败降级：连续失败超阈值或预算耗尽 → 改用无工具 LLM 兜底回答
"""
import asyncio
import json
from typing import List, Dict
from langchain_core.messages import BaseMessage, SystemMessage, ToolMessage, AIMessage

from app.llm.model_client import get_llm
from app.llm.prompts import QA_SYSTEM_PROMPT, QA_STYLE_PLAIN_ADDON, QA_STYLE_PRO_ADDON
from app.agents.tools import search_legal_cases, get_last_cases, reset_last_cases

# stream_answer 产出的控制信号：通知调用方「刚才流出的文字只是工具调用前的过渡语，请丢弃」
RESET_STREAM = object()


class QAAgent:
    """法律问答 Agent：LLM 在 ReAct 循环中自主调用检索工具，生成带引用的专业回答。"""

    # ---- 预算与护栏参数（可按需从 settings 读取覆盖）----
    MAX_TOOL_STEPS = 8       # 硬上限：单次回答最多执行几轮工具（成本天花板）
    MAX_TOOL_FAILURES = 3    # 连续失败阈值：达到即放弃工具、降级回答
    TOOL_TIMEOUT = 120       # 单次工具调用的墙钟超时（秒）
    HISTORY_WINDOW = 10      # 带给模型的历史对话条数
    # 每轮开头仅首次攒够这么多字再往外交付：工具调用前的过渡语通常只有一句（10~25 字），
    # 攒着攒着就随工具调用一起丢弃，不会在页面上闪一下又消失；一旦开始交付后立即逐 token 流式输出
    STREAM_HOLD_CHARS = 30

    def __init__(self):
        self.llm = get_llm()
        # 绑定工具后，模型能"看到"工具并自主决定是否调用
        self.llm_with_tools = self.llm.bind_tools([search_legal_cases])
        self.tools_map = {"search_legal_cases": search_legal_cases}

    def build_system_message(self, feedback: str = None, style: str = "plain") -> SystemMessage:
        """人设 + 表达风格（大白话/专业法条） + （质检重生成时的）改进意见"""
        style_addon = QA_STYLE_PRO_ADDON if style == "pro" else QA_STYLE_PLAIN_ADDON
        system_content = QA_SYSTEM_PROMPT + style_addon
        if feedback:
            system_content += (
                "\n\n## 上一轮质检反馈\n"
                "你上一次的回答未通过质量检查，请务必据此改进后重新回答：\n"
                f"{feedback}"
            )
        return SystemMessage(content=system_content)

    def build_messages(self, messages: List[BaseMessage], feedback: str = None, style: str = "plain") -> List[BaseMessage]:
        """组装 LLM 输入：system（人设 + 风格 + 质检反馈）+ 最近 10 条对话历史。"""
        return [self.build_system_message(feedback, style)] + list(messages)[-self.HISTORY_WINDOW:]

    def build_turn_messages(self, history: List[BaseMessage], turn_messages: List[BaseMessage],
                            feedback: str = None, style: str = "plain") -> List[BaseMessage]:
        """一轮工具循环内的完整输入：system + 已截断的历史 + 本轮全部工具往返。

        截断只对「历史对话」做一次（里面只有用户/助手消息，按条截不会切坏配对）；
        本轮的工具请求与结果必须整段保留——若把它们一起按 10 条截断，
        窗口开头会出现失去上级请求的工具结果，用户当前的问题也会被挤出窗口。
        """
        return [self.build_system_message(feedback, style)] + list(history) + list(turn_messages)

    async def stream_answer(self, messages: List[BaseMessage] = None, feedback: str = None,
                            style: str = "plain", on_status=None):
        """
        ReAct 循环 + 流式输出：
        - 每一轮 astream 逐 token 输出（开头先攒一小段），同时累积完整 AIMessage
        - 流结束检查 tool_calls：
            有 → 本轮的文字只是「工具调用前的过渡语」，不交付；已交付的产出 RESET_STREAM 让调用方丢弃，
                 然后执行工具、回传结果，再进下一轮
            无 → 这是最终回答，流式已输出完毕，结束
        - 预算耗尽或连续失败 → 降级为无工具 LLM 兜底回答
        """
        # 每次进入流式回答都初始化当前节点上下文的检索缓存：
        # LangGraph 每个节点在独立 ContextVar 中执行，若重试轮跳过 reset 会导致 _cases_holder 为 None，
        # 工具结果无法写回；保留上一轮 sources 的逻辑交由 workflow._qa_node 合并 state["sources"]。
        reset_last_cases()
        history = list(messages)[-self.HISTORY_WINDOW:] if messages else []
        turn_messages = []     # 本轮新增：带工具调用的 AI 消息 + 工具结果（完整保留，不截断）
        seen_calls = {}        # 重复调用检测：{(tool_name, 规范化args): 次数}
        failures = 0           # 连续工具失败计数
        final_text = ""

        for _ in range(self.MAX_TOOL_STEPS):
            full_response = None
            pending = ''            # 本轮攒着、还没往外交付的文字
            delivered = False       # 本轮是否已经往外交付过文字

            # ① 流式调用：逐 token 累积完整 response 供后续检查；文字先攒一小段再交付
            async for chunk in self.llm_with_tools.astream(
                self.build_turn_messages(history, turn_messages, feedback, style)
            ):
                if full_response is None:
                    full_response = chunk
                else:
                    full_response += chunk
                if chunk.content:
                    final_text += chunk.content
                    if delivered:
                        # 开头缓冲区已放行，后续每个 token 立即流式输出，避免一段一段蹦字
                        yield AIMessage(content=chunk.content)
                    else:
                        pending += chunk.content
                        if len(pending) >= self.STREAM_HOLD_CHARS:
                            delivered = True
                            yield AIMessage(content=pending)
                            pending = ''

            # ② 模型自主决策：没有工具调用 → 这就是最终回答
            if not (full_response and full_response.tool_calls):
                if pending:         # 不足一个交付单位的收尾文字
                    yield AIMessage(content=pending)
                break           #跳出for _ range循环--表示不调用工具，已经有答案了

            #-------- ③ 进入护栏：把本次 AI 的工具调用请求加入历史-------
            turn_messages.append(full_response)
            # 本轮的文字只是"工具调用前的话"，不是最终回答：还没交付的直接丢弃；
            # 已经交付过的（过渡语特别长时）通知调用方从页面和入库内容里清掉
            if delivered:
                yield RESET_STREAM
            final_text = ""
            pending = ""
            degraded = False    # 是否触发降级

            for index, tool_call in enumerate(full_response.tool_calls):
                tool_name = tool_call.get("name")
                tool_args = tool_call.get("args") or {}
                tool_call_id = tool_call.get("id")

                # 护栏 1：重复调用检测 —— 同一工具+相同参数 >=2 次，回灌警告
                #将（tool名字，参数）这个元组作为键，次数作为值
                sig = (tool_name, json.dumps(tool_args, sort_keys=True, ensure_ascii=False))
                seen_calls[sig] = seen_calls.get(sig, 0) + 1
                repeated = seen_calls[sig] >= 2

                # 护栏 2：工具名白名单
                if tool_name not in self.tools_map:
                    turn_messages.append(ToolMessage(
                        content=f"[错误] 未知工具: {tool_name}，请修正后重试。",
                        tool_call_id=tool_call_id,
                    ))
                    continue

                # 护栏 3：执行工具（try/except + 单次超时）
                if on_status:
                    on_status("retrieve", "正在检索相似法院判例与法条...", "running")
                try:
                    tool_result = await asyncio.wait_for(
                        self.tools_map[tool_name].ainvoke(tool_args),
                        timeout=self.TOOL_TIMEOUT,
                    )
                    failures = 0  # 成功即清零：这里维护的是「连续失败」计数
                    if on_status:
                        hit_count = len(get_last_cases())
                        on_status(
                            "retrieve",
                            f"已检索相似法院判例（命中 {hit_count} 篇参考）" if hit_count else "已完成判例库检索",
                            "done",
                        )
                except asyncio.TimeoutError:
                    failures += 1
                    tool_result = f"[错误] 工具调用超时（>{self.TOOL_TIMEOUT}s）。"
                    if on_status:
                        on_status("retrieve", "判例检索超时，改用法律知识分析", "done")
                except Exception as e:
                    failures += 1
                    tool_result = f"[错误] 工具调用失败: {e}。"
                    if on_status:
                        on_status("retrieve", "判例检索异常，改用法律知识分析", "done")

                # 提醒写进工具结果里：不能作为独立消息夹在「工具请求」与「工具结果」之间，
                # 那种消息顺序会被部分模型服务商直接拒收
                if repeated:
                    tool_result = (
                        "[提示] 你已用相同参数调用过该工具且结果未变，"
                        "请停止重复调用，基于已有信息继续作答。\n" + str(tool_result)
                    )

                # 把结果（或错误）回传给 LLM，让它基于此继续
                turn_messages.append(ToolMessage(
                    content=str(tool_result),
                    tool_call_id=tool_call_id,
                ))

                # 连续失败超阈值 → 放弃工具，走降级
                if failures >= self.MAX_TOOL_FAILURES:
                    # 同一条 AI 消息里剩余的工具调用也要逐一回传，否则请求与结果不配对
                    for rest in full_response.tool_calls[index + 1:]:
                        turn_messages.append(ToolMessage(
                            content="[错误] 连续调用失败，已放弃后续工具调用。",
                            tool_call_id=rest.get("id"),
                        ))
                    degraded = True
                    break

            if degraded:
                break  # 跳出外层工具循环，进入降级兜底

        # ④ 降级兜底：预算耗尽 / 连续失败 / 一直没产出最终文本
        if not final_text:
            # 用无工具 LLM 基于已有上下文重新生成：输入里始终带着用户的当前问题
            async for chunk in self.llm.astream(
                self.build_turn_messages(history, turn_messages, feedback, style)
            ):
                content = chunk.content or ""
                if content:
                    final_text += content
                    yield AIMessage(content=content)
            # 仍无输出：给出明确的失败说明，不能把「工具调用前的过渡语」当成回答
            if not final_text:
                final_text = "抱歉，我暂时没能基于检索到的资料生成可靠的回答，请稍后重试或换个问法。"
                yield AIMessage(content=final_text)

    def current_sources(self) -> List[Dict]:
        """读取最近一次工具检索到的案例，提取引用来源。"""
        return self._extract_sources(get_last_cases())

    def _extract_sources(self, cases: List[Dict]) -> List[Dict]:
        """从案例列表中提取前 5 个作为引用来源，附带裁判要旨与法条供右侧交互抽屉展示。"""
        sources = []
        for case in cases[:5]:
            if not (case.get("title") or case.get("case_number")):
                continue
            laws = case.get("laws") or []
            if isinstance(laws, str):
                laws = [laws]
            sources.append({
                "id": case.get("id") or case.get("case_id"),
                "title": case.get("title"),
                "case_number": case.get("case_number") or "",
                "court": case.get("court") or "",
                "date": case.get("judgment_date") or "",
                "case_type": case.get("case_type") or "",
                "content": case.get("summary") or case.get("content") or "",
                "laws": list(laws)[:6],
            })
        return sources
