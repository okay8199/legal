'''
重排序器
对检索结果进行重排序，提高搜索结果的质量。
'''

from typing import List,Dict

class Reranker:
    '''重排序器'''
    async def rerank(self,query:str,documents:List[Dict],top_k:int=5)->List[Dict]:
        '''
        重排文档
        Args:
            query (str): 查询文本
            documents (List[Dict]): 待重排的文档列表
            top_k (int, optional): 返回的文档数量。默认为5
        Returns:
            List[Dict]: 重排后的文档列表
        '''
        #去重
        query_terms=set(query.lower().split())
        scored_docs=[]

        for doc in documents:
            content=doc.get('content','')#提取内容
            title=doc.get('title','')#提取标题
            #如果有匹配的则为1,but 否则为0
            #sum后就知道有几个关键词匹配
            #分数越高 越匹配
            score=sum(1 for term in query_terms if term in content or term in title)
            scored_docs.append((score,doc))
        #排序
        scored_docs.sort(key =lambda x:x[0],reverse=True)
        return [doc for _,doc in scored_docs[:top_k]]


    