'''混合检索：关键词+向量检索（支持多块文档按 case_id 去重与 BM25 原子热刷新）'''
import asyncio
import json
import re
from typing import List, Dict, Optional
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document

from app.rag.vector_store import get_vector_store
from app.config import settings


def tokenize_zh(text: str) -> List[str]:
    """中文文本分词（无外部依赖）：
    英文/数字按整词保留；中文块按「相邻二字组(bigram)」切分（单个汉字的查询保留该字兜底）。
    只保留 bigram 可避免高频单字（如「一」「的」）造成无关文档的虚假命中。
    """
    tokens = []
    for seg in re.findall(r'[A-Za-z0-9]+|[\u4e00-\u9fff]+', text.lower()):
        if seg.isascii():
            tokens.append(seg)
        elif len(seg) == 1:
            tokens.append(seg)
        else:
            tokens.extend(seg[i:i + 2] for i in range(len(seg) - 1))
    return tokens


def _deserialize_laws(raw):
    """兼容 Chroma metadata 中以 JSON 字符串或列表存储的 laws 字段。"""
    if raw is None:
        return None
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return []
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return parsed
            except Exception:
                pass
        return [x.strip() for x in s.split("、") if x.strip()]
    return [str(raw)]


class HybridRetriever:
    '''混合检索器'''

    def __init__(self, vector_store):
        self.vector_store = vector_store
        # BM25 检索器 — 从向量数据库加载已有文档初始化（中文分词）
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
                if doc
            ]
            if docs:
                return BM25Retriever.from_documents(docs, preprocess_func=tokenize_zh)
        return None

    async def refresh_bm25(self) -> int:
        """后台线程重新拉取 Chroma 文档构建新的 BM25Retriever 并原子替换，不中断并发查询。"""
        new_bm25 = await asyncio.to_thread(self._init_bm25_from_store)
        self.bm25_retriever = new_bm25
        return len(new_bm25.docs) if new_bm25 is not None else 0

    # -------------------检索数据---------------------

    async def retrieve(
        self,
        query: str,
        top_k: int = 10,
        filters: Optional[Dict] = None,
    ) -> List[Dict]:
        '''混合检索'''
        # 向量检索（多取候选以应对多块文档按 case_id 去重）
        vector_docs = await self._vector_search_with_score(query, max(top_k * 3, 15), filters)

        # BM25检索（中文分词，只保留有实际命中的文档）
        bm25_docs = self._bm25_search(query)

        # 合并并按 case_id 去重
        merged = self._merge_results(vector_docs, bm25_docs, top_k)
        return merged

    async def _vector_search_with_score(
        self, query: str, top_k: int, filters: Optional[Dict]
    ) -> List[Document]:
        '''向量检索 + 相似度阈值过滤：
        Chroma 返回余弦距离（越小越相似），距离 >= RAG_SCORE_THRESHOLD 视为与问题无关，
        直接丢弃；并把相似度（1 - 距离）写入 metadata['score']，供重排/展示使用。
        '''
        raw = await self.vector_store.asimilarity_search_with_score(
            query, k=top_k, filter=filters
        )
        docs = []
        for doc, distance in raw:
            if distance >= settings.RAG_SCORE_THRESHOLD:
                continue
            doc.metadata['score'] = round(1 - distance, 4)
            docs.append(doc)
        return docs

    def _bm25_search(self, query: str) -> List[Document]:
        '''BM25 检索：只保留 score > 0 的文档。'''
        bm25 = self.bm25_retriever  # 读取局部引用，配合 refresh_bm25 原子替换
        if not bm25:
            return []
        scores = bm25.vectorizer.get_scores(tokenize_zh(query))
        hits = [
            (score, doc)
            for score, doc in zip(scores, bm25.docs)
            if score > 0
        ]
        hits.sort(key=lambda x: x[0], reverse=True)
        return [doc for _, doc in hits]

    def _merge_results(self, vector_docs: List, bm25_docs: List, top_k: int) -> List[Dict]:
        '''合并两个检索结果并按 case_id（兼容 id）去重，确保同一长文档不重复占坑'''
        seen_ids = set()
        results = []

        # 向量检索结果优先（按相似度从高到低保留最优分块）
        for doc in vector_docs:
            if hasattr(doc, 'metadata'):
                doc_id = doc.metadata.get('case_id') or doc.metadata.get('id')
                if doc_id and doc_id not in seen_ids:
                    results.append(self._doc_to_dict(doc))
                    seen_ids.add(doc_id)

        # BM25检索结果补充
        for doc in bm25_docs:
            if hasattr(doc, 'metadata'):
                doc_id = doc.metadata.get('case_id') or doc.metadata.get('id')
                if doc_id and doc_id not in seen_ids:
                    results.append(self._doc_to_dict(doc))
                    seen_ids.add(doc_id)

        return results[:top_k]

    def _doc_to_dict(self, doc) -> Dict:
        meta = doc.metadata or {}
        return {
            "id": meta.get("case_id") or meta.get("id"),
            "title": meta.get("title"),
            "content": doc.page_content,
            "case_number": meta.get("case_number"),
            "court": meta.get("court"),
            "judgment_date": meta.get("judgment_date"),
            "summary": meta.get("summary"),
            "laws": _deserialize_laws(meta.get("laws")),
            "score": meta.get("score", 0),
        }
