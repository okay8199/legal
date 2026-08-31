"""
案例检索 Agent — 封装检索 + 重排序的完整流程
"""
from typing import List, Dict
from app.rag.retriever import HybridRetriever
from app.rag.reranker import Reranker
from app.config import settings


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
        #初始检索--多路召回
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
            return candidates
        
    async def search_by_keywords(self, keywords: List[str], top_k: int = 10) -> List[Dict]:
        query = " ".join(keywords)
        return await self.retrieve(query, top_k)

    async def search_by_article(self, article: str, top_k: int = 10) -> List[Dict]:
        filters = {"laws": {"$contains": article}}
        return await self.retrieve(article, top_k, filters)