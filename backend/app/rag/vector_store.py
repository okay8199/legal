from typing import List, Dict, Optional, Tuple
from app.rag.embeddings import get_embeddings
from langchain_chroma import Chroma
from langchain_core.documents import Document
from app.config import settings

_vector_store = None


async def get_vector_store():
    '''异步初始化向量库（懒加载，全局单例）'''
    global _vector_store
    if _vector_store is None:
        embeddings = get_embeddings()
        _vector_store = Chroma(
            persist_directory=settings.VECTOR_STORE_PATH,
            embedding_function=embeddings,
            collection_name="legal_cases",
            # 必须显式指定余弦空间：Chroma 默认是 l2，返回的是欧氏距离平方，
            # RAG_SCORE_THRESHOLD 的「余弦距离」语义只在这里为真
            collection_configuration={"hnsw": {"space": "cosine"}},
        )
        _warn_if_not_cosine(_vector_store)
    return _vector_store


async def init_vector_store():
    '''应用启动时初始化向量库'''
    return await get_vector_store()


def _warn_if_not_cosine(store: Chroma) -> None:
    """集合空间不是 cosine 时给出醒目告警（旧索引/外部建库的典型情况）。

    l2 空间下 Chroma 返回欧氏距离平方，阈值过滤和 score 展示的语义都会错。
    """
    try:
        configuration = getattr(store._collection, "configuration", None) or {}
        space = (configuration.get("hnsw") or {}).get("space")
        if space != "cosine":
            print(
                f"[警告] 向量集合 legal_cases 的空间是 {space!r} 而不是 cosine，"
                f"RAG_SCORE_THRESHOLD 的余弦距离语义不成立。"
                f"请删除 {settings.VECTOR_STORE_PATH} 后重新运行 scripts/build_index.py。"
            )
    except Exception:
        pass


class VectorStoreManager:
    '''向量存储管理器'''

    def __init__(self, store):
        self.store = store

    @classmethod
    async def create(cls):
        '''异步工厂：await get_vector_store() 拿到 Chroma 实例'''
        store = await get_vector_store()
        return cls(store)

    def add_documents(self, documents: List[Document], ids: Optional[List[str]] = None) -> List[str]:
        '''添加文档，返回文档 ID 列表。传入 ids 可保证重复执行时按同 id 覆盖而不是重复入库'''
        return self.store.add_documents(documents, ids=ids)

    def delete_by_case_id(self, case_id: str) -> None:
        '''按 case_id 删除该文档在向量库中的全部分块（同时兼容清理旧版单条 id=case_id 的记录）'''
        cid = str(case_id)
        try:
            self.store._collection.delete(where={"case_id": cid})
        except Exception:
            pass
        try:
            self.store.delete(ids=[cid])
        except Exception:
            pass

    def similarity_search(
        self, query: str, k: int = 3, filter: Optional[Dict] = None
    ) -> List[Document]:
        return self.store.similarity_search(query, k, filter=filter)

    def similarity_search_with_score(
        self, query: str, k: int = 3, filter: Optional[Dict] = None
    ) -> List[Tuple[Document, float]]:
        return self.store.similarity_search_with_score(query, k, filter=filter)
