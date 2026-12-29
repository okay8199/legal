"""
案例检索 API 路由
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import List, Optional

from app.service.case_service import CaseService

router = APIRouter()

class CaseDetail(BaseModel):
    """
    案例详情（除 id/title 外，数据库字段均可空，模型必须与之对齐，否则空值直接 500）
    """
    id: str                                 # 案例唯一标识
    title: str                              # 案例标题
    case_number: Optional[str] = None       # 案号
    court: Optional[str] = None             # 审理法院
    judgment_date: Optional[str] = None     # 裁判日期
    case_type: Optional[str] = None         # 案件类型（民事/劳动争议等）
    summary: Optional[str] = None           # 裁判要旨/案情摘要
    content: Optional[str] = None           # 裁判文书全文（仅详情接口返回）
    laws: Optional[List[str]] = None        # 引用的法条列表

'''-------------查询所有案例------------------'''
@router.get('/search')
async def search_cases_get(
    q: str = Query("", description="搜索关键词（为空时按标题首字母排序返回全部）"),
    court: Optional[str] = Query(None, description="法院（全名或层级名，如中级人民法院）"),
    case_type: Optional[str] = Query(None, description="案件类型"),
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0, description="跳过的条数，配合 limit 翻页")):
    service=CaseService()
    results,total=await service.search(query=q,
                                 court=court,
                                 case_type=case_type,
                                 limit=limit,
                                 offset=offset
                                 )
    # total 是满足条件的总数（不是本页条数），前端据此显示「共找到 N 条」和翻页
    return {'cases':results,'total':total,'limit':limit,'offset':offset}




'''-------------单个案例检索------------------'''
@router.get('/{case_id}',response_model=CaseDetail)
async def get_case_detail(case_id:str):
    service=CaseService()

    case=await service.get_by_id(case_id)

    if not case:
        raise HTTPException(status_code=404,detail='案例不存在')

    return CaseDetail(**case)
    