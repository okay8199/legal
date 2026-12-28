"""
案例检索 Agent — 封装检索 + 重排序的完整流程
"""
import asyncio
from typing import List, Dict
from app.rag.retriever import HybridRetriever
from app.rag.reranker import Reranker
from app.config import settings

# 进程级共享实例：构建时要读取向量库全部文档重建 BM25 索引，代价随语料线性增长，
# 必须复用而不是每个请求建一份（HybridRetriever.retrieve 只读，可安全并发共享）
_shared_agent: "RetrievalAgent | None" = None
_init_lock = asyncio.Lock()


async def get_retrieval_agent() -> "RetrievalAgent":
    """获取共享的 RetrievalAgent（懒加载 + 加锁，避免并发请求重复构建）"""
    global _shared_agent
    if _shared_agent is None:
        async with _init_lock:
            if _shared_agent is None:
                _shared_agent = await RetrievalAgent.create()
    return _shared_agent


async def refresh_retrieval_index() -> int:
    """知识库在线增删或全量重建后，原子热刷新共享 RetrievalAgent 的内存 BM25 索引并返回当前总分块数。"""
    global _shared_agent
    async with _init_lock:
        if _shared_agent is None:
            _shared_agent = await RetrievalAgent.create()
            bm25 = _shared_agent.retriever.bm25_retriever
            return len(bm25.docs) if bm25 is not None else 0
        return await _shared_agent.retriever.refresh_bm25()


class RetrievalAgent:
    '''案例检索Agent'''

    def __init__(self, retriever, reranker):
        self.retriever = retriever
        self.reranker = reranker

    @classmethod
    async def create(cls):
        '''异步工厂'''
        retriever = await HybridRetriever.create()
        reranker = Reranker() if settings.RERANK_ENABLED else None
        return cls(retriever, reranker)

    async def retrieve(self,query:str,top_k:int=5,filters:Dict=None)->List[Dict]:
        '''检索相关案例
            参数
            query (str): 检索文本
            top_k (int, optional): 检索的案例数量。默认为5
            filters (Dict, optional): 筛选条件。默认为None
            返回值:
            List[Dict]: 检索到的案例列表

        '''
        #初始检索--多路召回（多取 3 倍候选供重排挑选）
        candidates=await self.retriever.retrieve(
            query,
            top_k=top_k *3,
            filters=filters
        )
        #重排序
        if self.reranker and candidates:
            ranked=await self.reranker.rerank(
                query,
                candidates,
                top_k=top_k
            )

            return ranked[:top_k]

        else:
            # 未启用重排：候选是 top_k*3 条，必须截断到 top_k，否则返回 3 倍数量
            return candidates[:top_k]

    async def search_by_keywords(self, keywords: List[str], top_k: int = 10) -> List[Dict]:
        query = " ".join(keywords)
        return await self.retrieve(query, top_k)

    async def search_by_article(self, article: str, top_k: int = 10) -> List[Dict]:
        filters = {"laws": {"$contains": article}}
        return await self.retrieve(article, top_k, filters)
