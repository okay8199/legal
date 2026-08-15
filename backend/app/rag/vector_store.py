from typing import List, Dict, Optional, Tuple
from app.rag.embeddings import get_embeddings
from langchain_chroma import Chroma
from langchain_core.documents import Document
from app.config import settings

_vector_store = None

async def init_vector_store():
    '''异步初始化向量库'''
    global _vector_store
    embeddings = get_embeddings()
    _vector_store=Chroma(
        persist_directory=settings.VECTOR_STORE_PATH,
        embedding_function=embeddings,
        collection_name="legal_cases",
    )
    return _vector_store



async def get_vector_store():
    '''异步初始化向量库'''
    global _vector_store
    if _vector_store is None:
        embeddings = get_embeddings()
        _vector_store=Chroma(
            persist_directory=settings.VECTOR_STORE_PATH,
            embedding_function=embeddings,
            collection_name="legal_cases",
        )
    return _vector_store



class VectorStoreManager:
    '''向量存储管理器'''

    def __init__(self, store):
        self.store = store

    @classmethod
    async def create(cls):
        '''异步工厂：await get_vector_store() 拿到 Chroma 实例'''
        store = await get_vector_store()
        return cls(store)

    def add_documents(self, documents: List[Document]) -> List[str]:
        '''添加文档，返回文档 ID 列表'''
        return self.store.add_documents(documents)

    def similarity_search(
        self, query: str, k: int = 3, filter: Optional[Dict] = None
    ) -> List[Document]:
        return self.store.similarity_search(query, k, filter=filter)

    def similarity_search_with_score(
        self, query: str, k: int = 3, filter: Optional[Dict] = None
    ) -> List[Tuple[Document, float]]:
        return self.store.similarity_search_with_score(query, k, filter=filter)