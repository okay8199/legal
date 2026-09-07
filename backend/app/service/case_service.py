'''查询案例'''

from typing import List, Optional
from tortoise.expressions import Q
from app.models.Case import Case

class CaseService:
    '''---------------------搜索案例服务--------------'''
    async def get_by_id(self,case_id:str)->Optional[Case]:
        '''根据案例id查询案例'''
        case=await Case.get_or_none(id=case_id)
        if case:
            return case.to_dict()

        return None


    async def search(self,query:str,case_type:Optional[str]=None,
                     court:Optional[str]=None,
                    limit:int=10)->List[Case]:
        '''根据关键词和筛选条件进行搜索案例
        参数：
        query (str): 关键词
        case_type (Optional[str], optional): 案例类型。默认为None
        court (Optional[str], optional): 法院名称。默认为None
        limit (int, optional): 搜索结果数量。默认为10

        返回值：
        List[Case]: 搜索到的案例列表
        
        '''

        qs=Case.all()
        if query:
            qs=qs.filter(
                Q(title__icontains=query)
                | Q(summary__icontains=query)
                | Q(content__icontains=query)
                | Q(case_number__icontains=query)
            )

        if case_type:
            qs=qs.filter(case_type=case_type)

        if court:
            qs=qs.filter(court=court)

        cases=await qs.limit(limit=limit)

        return [case.to_dict() for case in cases]        
