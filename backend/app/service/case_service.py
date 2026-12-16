'''查询案例'''

from typing import List, Optional, Tuple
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


    # 前端「法院」下拉给的是法院层级，而不是法院全名
    COURT_LEVELS = ('最高人民法院', '高级人民法院', '中级人民法院', '基层人民法院')

    @staticmethod
    def court_filter(court:str)->Q:
        '''按法院筛选：传完整法院名或层级名都能匹配。

        中级/高级/最高本来就是法院全名的一部分，按「包含」匹配即可；
        「基层人民法院」不会出现在任何法院全名里（如「北京市朝阳区人民法院」），
        只能反过来定义：名称以「法院」结尾、且不含更高层级。
        '''
        if court=='基层人民法院':
            return (Q(court__endswith='法院')
                    & ~(Q(court__icontains='中级') | Q(court__icontains='高级') | Q(court__icontains='最高')))
        return Q(court__icontains=court)

    async def search(self,query:str,case_type:Optional[str]=None,
                     court:Optional[str]=None,
                     limit:int=10,offset:int=0)->Tuple[List[dict],int]:
        '''根据关键词和筛选条件进行搜索案例
        参数：
            query (str): 关键词
            case_type (Optional[str], optional): 案件类型。默认为None
            court (Optional[str], optional): 法院全名或层级名。默认为None
            limit (int, optional): 搜索结果数量。默认为10
            offset (int, optional): 跳过的条数，配合 limit 翻页。默认为0

        返回值：
            Tuple[List[dict], int]: (本页的案例, 满足条件的总数)
            总数不受 limit 影响，供前端显示「共找到 N 条」和翻页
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
            qs=qs.filter(self.court_filter(court))

        total=await qs.count()
        # 固定排序：否则两次请求同一页的内容可能不同，翻页会重复或漏掉
        cases=await qs.order_by('created_at','id').limit(limit).offset(offset)

        return [case.to_dict() for case in cases], total
