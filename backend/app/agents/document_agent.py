'''法律文书生成
生成起诉状 答辩状 合同等法律文书
'''
import json
from typing import List, Dict
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from app.llm.model_client import get_llm
from app.llm.prompts import DOCUMENT_TEMPLATES, DOCUMENT_INFO_PROMPT


class DocumentAgent:
    """
    法律文书生成 Agent
    """
    DOCUMENT_TYPES = {
        "起诉状": "civil_complaint",
        "答辩状": "defense_statement",
        "合同": "contract",
        "律师函": "lawyer_letter",
        "上诉状": "appeal_statement",
    }

    def __init__(self):
        self.llm = get_llm()

    async def extract_document_info(self, query: str, history: str = "") -> Dict:
        '''
        意图为 document 时，从用户需求中抽取文书类型与参数
        （由工作流的意图节点调用，写入 state 的 document_type / document_params）

        history 是当前问题之前的最近几轮对话：用户说「把被告改成王五」时，
        文书类型和其余参数都要从上一份文书里带过来，只看当前这句话会全部丢失
        '''
        try:
            prompt = ChatPromptTemplate.from_template(DOCUMENT_INFO_PROMPT)
            chain = prompt | self.llm | StrOutputParser()
            raw = (await chain.ainvoke(
                {'query': query, 'history': history or '（无）'}
            )).strip()
            # 模型可能用 markdown 代码围栏或说明文字包裹 JSON，只取花括号部分
            start, end = raw.find('{'), raw.rfind('}')
            if start != -1 and end > start:
                raw = raw[start:end + 1]
            data = json.loads(raw)

            doc_type = data.get('document_type') or ''
            if doc_type not in self.DOCUMENT_TYPES:
                # 兼容英文 key（civil_complaint）与「民事答辩状」这类带前缀的写法
                for zh, en in self.DOCUMENT_TYPES.items():
                    if doc_type == en or zh in doc_type:
                        doc_type = zh
                        break
                else:
                    doc_type = '起诉状'

            params = data.get('params')
            return {'document_type': doc_type,
                    'params': params if isinstance(params, dict) else {}}
        except Exception:
            # 抽取失败时回落默认值，行为与旧版一致（_document_node 的默认参数）
            return {'document_type': '起诉状', 'params': {}}


    def _build_chain(self,document_type:str,params:dict,query:str,references:Dict,
                     feedback:str=None,history:str=""):
        template_key=self.DOCUMENT_TYPES.get(document_type,'civil_complaint')
        template=DOCUMENT_TEMPLATES.get(template_key,'')

        # 用户输入里的 {xx} 会被 ChatPromptTemplate 当成模板变量，
        # 先转义成 {{xx}}，格式化后原样还原为 {xx}
        user_prompt=self.build_user_prompt(document_type,params,query,references,template,feedback,history)
        user_prompt=user_prompt.replace('{','{{').replace('}','}}')

        prompt=ChatPromptTemplate.from_messages([
                     ('system','你是一位专业的法律文书撰写专家，请根据用户需求和法律规范生成专业的法律文书'),
                     ('human',user_prompt)
                 ])
        chain =prompt | self.llm
        return chain

         


    async def generate(
            self,
            document_type:str,
            params:Dict,
            query:str,
            references:List[Dict]=None,
            feedback:str=None,
            history:str=""
    )->Dict:
        '''
        生成法律文档
        参数
            document_type (str): 文档类型
            params (Dict): 文档参数
            query (str): 查询文本
            references (List[Dict], optional): 参考文档列表。默认为None
            feedback (str, optional): 质检反馈，用于重新生成时改进
            history (str, optional): 当前问题之前的最近几轮对话
        返回
            生成的文书内容

        '''

        chain =self._build_chain(document_type,params,query,references,feedback,history) | StrOutputParser()

        content=await chain.ainvoke({})

        return {
            'content':content,
            'document_type':document_type,
            'references':references
        }


    async def astream_generate(
                self,
                document_type:str,
                params:Dict,
                query:str,
                references:List[Dict]=None,
                feedback:str=None,
                history:str=""
        ):
            '''
            生成法律文档
            参数
                document_type (str): 文档类型
                params (Dict): 文档参数
                query (str): 查询文本
                references (List[Dict], optional): 参考文档列表。默认为None
                feedback (str, optional): 质检反馈，用于重新生成时改进
                history (str, optional): 当前问题之前的最近几轮对话
            返回
                生成的文书内容

            '''
            '''---------流式输出------------'''
            chain =self._build_chain(document_type,params,query,references,feedback,history)
            async for chunk in chain.astream({}):
                yield chunk

    def build_user_prompt(self,document_type:str,params:Dict,
                          query:str,references:List[Dict],
                          template:str,feedback:str=None,history:str=""):
        '''----------生成用户提示词-------------'''
        prompt_parts=[
            f'帮我生成一份{document_type},',
            f'\n用户需求:{query}',
        ]
        if history:
            # 多轮修改时沿用之前给过的信息：本次需求没提到的内容以此为准
            prompt_parts.append(f'\n最近的对话（其中可能已有此前生成过的文书，本次没提到的信息请沿用）：\n{history}')
        prompt_parts.append('\n文书参数：')
        for k,v in params.items():
            prompt_parts.append(f'{k}:{v}')

        if references:
            prompt_parts.append(f'\n参考案例：{self._format_references(references)}')
        if feedback:
            # 质检反馈：重新生成时据此改进
            prompt_parts.append(f'\n## 上一轮质检反馈\n上次生成的文书未通过质量检查，请据此改进：\n{feedback}')
        if template:
            # 有模板骨架：严格照此结构填空，保证格式齐整
            prompt_parts.append(f"\n请严格按照以下格式模板生成，将参数与需求填入对应位置，保持结构完整：\n{template.strip()}")
        else:
            prompt_parts.append(f"\n请严格按照{document_type}的标准格式和法律规范生成文书。")
        return "\n".join(prompt_parts)


    def _format_references(self,references:List[Dict])->str:
        '''格式化案例：将案例转为字符串'''
        if not references:
            return '无参考案例。'
        formatted=[]
        for ref in references[:2]:
                formatted.append(
                    f"{ref.get('title')} {ref.get('content')}"
                )

        return '\n'.join(formatted)