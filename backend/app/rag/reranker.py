'''
重排序器
对检索结果进行重排序，提高搜索结果的质量。
'''

from typing import List, Dict

from app.rag.retriever import tokenize_zh


class Reranker:
    '''重排序器'''
    async def rerank(self, query: str, documents: List[Dict], top_k: int = 5) -> List[Dict]:
        '''
        重排文档
        Args:
            query (str): 查询文本
            documents (List[Dict]): 待重排的文档列表（含向量相似度 score）
            top_k (int, optional): 返回的文档数量。默认为5
        Returns:
            List[Dict]: 重排后的文档列表
        '''
        # 中文分词后的查询词集（原实现对中文 query 整体当作一个词，无法匹配，导致排序失效）
        query_terms = set(tokenize_zh(query))
        scored_docs = []

        for doc in documents:
            content = doc.get('content', '')  # 提取内容
            title = doc.get('title', '')      # 提取标题
            # 关键词命中数（中文已分词，能正确统计；分数越高越匹配）
            hits = sum(1 for term in query_terms if term in content or term in title)
            # 向量相似度（retriever 已写入 score，缺失时按 0 处理）
            vec_score = float(doc.get('score') or 0.0)
            scored_docs.append((hits, vec_score, doc))

        # 关键词命中数优先，其次向量相似度：既能体现精准匹配，又能让语义相近的案例参与排序
        scored_docs.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [doc for _, _, doc in scored_docs[:top_k]]
