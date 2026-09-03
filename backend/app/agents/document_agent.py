'''法律文书生成
生成起诉状 答辩状 合同等法律文书
'''
from typing import List, Dict
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from app.llm.model_client import get_llm
from app.llm.prompts import DOCUMENT_TEMPLATES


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


    def _build_chain(self,document_type:str,params:dict,query:str,references:Dict,feedback:str=None):
        template_key=self.DOCUMENT_TYPES.get(document_type,'civil_complaint')
        template=DOCUMENT_TEMPLATES.get(template_key,'')

        prompt=ChatPromptTemplate.from_messages([
                     ('system','你是一位专业的法律文书撰写专家，请根据用户需求和法律规范生成专业的法律文书'),
                     ('human',self.build_user_prompt(document_type,params,query,references,template,feedback))
                 ])
        chain =prompt | self.llm
        return chain

         


    async def generate(
            self,
            document_type:str,
            params:Dict,
            query:str,
            references:List[Dict]=None,
            feedback:str=None
    )->Dict:
        '''
        生成法律文档
        参数
            document_type (str): 文档类型
            params (Dict): 文档参数
            query (str): 查询文本
            references (List[Dict], optional): 参考文档列表。默认为None
            feedback (str, optional): 质检反馈，用于重新生成时改进
        返回
            生成的文书内容

        '''

        chain =self._build_chain(document_type,params,query,references,feedback) | StrOutputParser()

        content=await chain.ainvoke()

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
                feedback:str=None
    ):
            '''
            生成法律文档
            参数
                document_type (str): 文档类型
                params (Dict): 文档参数
                query (str): 查询文本
                references (List[Dict], optional): 参考文档列表。默认为None
                feedback (str, optional): 质检反馈，用于重新生成时改进
            返回
                生成的文书内容

            '''
            '''---------流式输出------------'''
            chain =self._build_chain(document_type,params,query,references,feedback)
            async for chunk in chain.astream({}):
                yield chunk

    def build_user_prompt(self,document_type:str,params:Dict,
                          query:str,references:List[Dict],
                          template:str,feedback:str=None):
        '''----------生成用户提示词-------------'''
        prompt_parts=[
            f'帮我生成一份{document_type},',
            f'\n用户需求:{query}',
            f'\n文书参数：'
        ]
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