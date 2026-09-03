'''混合检索：关键词+向量检索'''


from typing import List, Dict, Optional
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document

from app.rag.vector_store import get_vector_store
from app.config import settings


class HybridRetriever:
    '''混合检索器'''

    def __init__(self, vector_store):
        self.vector_store = vector_store

        # 初始化向量检索器
        self.vector_retriever = self.vector_store.as_retriever(
            search_kwargs={"k": settings.RAG_TOP_K * 2}
        )

        # BM25 检索器 — 从向量数据库加载已有文档初始化
        self.bm25_retriever = self._init_bm25_from_store()

    @classmethod
    async def create(cls):
        '''异步工厂：await get_vector_store() 拿到 Chroma 实例'''
        store = await get_vector_store()
        return cls(store)

    def _init_bm25_from_store(self):
        '''从向量数据库加载已有文档 初始化BM25检索器'''
        existing = self.vector_store.get()  # 获取所有文档
        if existing and existing.get('documents'):
            docs = [
                Document(page_content=doc, metadata=metadata or {})
                for doc, metadata in zip(existing.get('documents'), existing.get('metadatas'))
            ]
            return BM25Retriever.from_documents(docs)
        return None

    # -------------------检索数据---------------------

    async def retrieve(
        self,
        query: str,
        top_k: int = 10,
        filters: Optional[Dict] = None,
    ) -> List[Dict]:
        '''混合检索'''
        # 向量检索
        vector_docs = await self.vector_retriever.ainvoke(
            query,
            filter=filters,      # 单数 filter，直接进 similarity_search
            k=top_k,             #  top_k 用上
        )

        # BM25检索
        bm25_docs = []
        if self.bm25_retriever:
            bm25_docs = await self.bm25_retriever.ainvoke(query)

        # 合并去重
        merged = self._merge_results(vector_docs, bm25_docs, top_k)
        return merged

    def _merge_results(self, vector_docs: List, bm25_docs: List, top_k: int) -> List[Dict]:
        '''合并两个检索结果'''
        seen_ids = set()
        results = []

        # 向量检索结果优先
        for doc in vector_docs:
            if hasattr(doc, 'metadata'):
                doc_id = doc.metadata.get('id')
                if doc_id and doc_id not in seen_ids:
                    results.append(self._doc_to_dict(doc))
                    seen_ids.add(doc_id)

        # BM25检索结果
        for doc in bm25_docs:
            if hasattr(doc, 'metadata'):
                doc_id = doc.metadata.get('id')
                if doc_id and doc_id not in seen_ids:
                    results.append(self._doc_to_dict(doc))
                    seen_ids.add(doc_id)

        return results[:top_k]

    def _doc_to_dict(self, doc) -> Dict:
        return {
            "id": doc.metadata.get("id"),
            "title": doc.metadata.get("title"),
            "content": doc.page_content,
            "case_number": doc.metadata.get("case_number"),
            "court": doc.metadata.get("court"),
            "judgment_date": doc.metadata.get("judgment_date"),
            "summary": doc.metadata.get("summary"),
            "laws": doc.metadata.get("laws"),
            "score": doc.metadata.get("score", 0),
        }
