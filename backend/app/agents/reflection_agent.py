"""
反思（自审）Agent — 对 LLM 生成的答案 / 文书做质量检查

返回一行裁决：
- "PASS"：合格
- "FAIL: <改进意见>"：不合格，意见供生成节点重新生成时参考
"""
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from app.llm.model_client import get_llm
from app.llm.prompts import REFLECTION_PROMPT


class ReflectionAgent:
    """内容质量审查 Agent"""

    def __init__(self):
        self.llm = get_llm()
        self.prompt = ChatPromptTemplate.from_template(REFLECTION_PROMPT)
        self.chain = self.prompt | self.llm | StrOutputParser()

    async def check(self, query: str, intent: str, response: str) -> str:
        """检查给定答复是否合格，返回 "PASS" 或 "FAIL: ..." 裁决"""
        verdict = await self.chain.ainvoke({
            "query": query,
            "intent": intent,
            "response": response,
        })
        return verdict.strip()
