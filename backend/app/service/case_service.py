'''查询案例'''

from typing import List, Optional, Tuple
from tortoise.expressions import Q
from app.models.Case import Case

# GB2312 一级汉字拼音首字母分界码点（覆盖 3755 个常用汉字，严格按汉语拼音排序）
_GBK_PINYIN_BOUNDARIES = (
    (0xB0A1, "a"), (0xB0C5, "b"), (0xB2C1, "c"), (0xB4EE, "d"),
    (0xB6EA, "e"), (0xB7A2, "f"), (0xB8C1, "g"), (0xB9FE, "h"),
    (0xBBF7, "j"), (0xBFA6, "k"), (0xC0AC, "l"), (0xC2E8, "m"),
    (0xC4C3, "n"), (0xC5B6, "o"), (0xC5BE, "p"), (0xC6DA, "q"),
    (0xC8BB, "r"), (0xC8F6, "s"), (0xCBFA, "t"), (0xCDDA, "w"),
    (0xCEF4, "x"), (0xD1B9, "y"), (0xD4D1, "z"),
)

_LEADING_PUNCT = " \t\r\n《》「」『』【】[]()（）\"'“”‘’·-—_、，。：:;；"


def _char_pinyin_key(ch: str) -> Tuple[int, str, bytes]:
    """生成单字符排序键：中文与英文统一按 A-Z 首字母混排，同首字母汉字按 GBK 拼音序排列。"""
    if ch.isascii():
        low = ch.lower()
        if "a" <= low <= "z":
            return (0, low, low.encode("ascii"))
        if "0" <= low <= "9":
            return (1, low, low.encode("ascii"))
        return (2, low, low.encode("ascii"))

    try:
        gbk = ch.encode("gb18030")
    except UnicodeEncodeError:
        return (3, ch, ch.encode("utf-8"))

    if len(gbk) == 2:
        code = (gbk[0] << 8) + gbk[1]
        if 0xB0A1 <= code <= 0xD7F9:
            initial = "z"
            for start_code, letter in _GBK_PINYIN_BOUNDARIES:
                if code >= start_code:
                    initial = letter
                else:
                    break
            return (0, initial, gbk)
        return (2, ch, gbk)

    return (3, ch, gbk)


def _title_sort_key(title: str) -> Tuple:
    """按标题首字母（中文拼音首字母 / 英文不区分大小写）生成稳定排序键。"""
    cleaned = (title or "").lstrip(_LEADING_PUNCT)
    # 取前 24 个字符即可精准区分同前缀标题，避免超长标题带来多余开销
    return (tuple(_char_pinyin_key(ch) for ch in cleaned[:24]), (title or "").lower())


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

    async def search(self,query:str="",case_type:Optional[str]=None,
                     court:Optional[str]=None,
                     limit:int=10,offset:int=0)->Tuple[List[dict],int]:
        '''根据关键词和筛选条件进行搜索案例；当关键词为空时，按标题首字母排序返回全部满足筛选条件的案例。
        参数：
            query (str): 关键词（可为空）
            case_type (Optional[str], optional): 案件类型。默认为None
            court (Optional[str], optional): 法院全名或层级名。默认为None
            limit (int, optional): 搜索结果数量。默认为10
            offset (int, optional): 跳过的条数，配合 limit 翻页。默认为0

        返回值：
            Tuple[List[dict], int]: (本页的案例, 满足条件的总数)
            总数不受 limit 影响，供前端显示「共找到 N 条」和翻页
        '''
        clean_query = (query or "").strip()
        qs=Case.all()
        if clean_query:
            qs=qs.filter(
                Q(title__icontains=clean_query)
                | Q(summary__icontains=clean_query)
                | Q(content__icontains=clean_query)
                | Q(case_number__icontains=clean_query)
            )

        if case_type:
            qs=qs.filter(case_type=case_type)

        if court:
            qs=qs.filter(self.court_filter(court))

        if not clean_query:
            # 无关键词时：只取轻量 (id, title) 做首字母排序与分页，再回查本页完整字段
            rows = await qs.values('id', 'title')
            total = len(rows)
            rows.sort(key=lambda r: (_title_sort_key(r['title'] or ''), str(r['id'])))
            page_ids = [r['id'] for r in rows[offset: offset + limit]]
            if not page_ids:
                return [], total
            cases_map = {c.id: c for c in await Case.filter(id__in=page_ids)}
            cases = [cases_map[cid] for cid in page_ids if cid in cases_map]
            return [case.to_dict() for case in cases], total

        total=await qs.count()
        # 固定排序：否则两次请求同一页的内容可能不同，翻页会重复或漏掉
        cases=await qs.order_by('created_at','id').limit(limit).offset(offset)

        return [case.to_dict() for case in cases], total
