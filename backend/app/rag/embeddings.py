import os 
from langchain_huggingface import HuggingFaceEmbeddings
from app.config import settings

#定位模型目录----获取当前模型最前目录backend,将backend与models目录拼接起来
#backend/models
_LOCAL_MODEL_DIR=os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'models'
)

_embedding=None
def get_embeddings():
    global _embedding
    if _embedding is None:
        model_name=settings.EMBEDDING_MODEL
        #backend/models/BAAI/bge-small-zh
        local_path=os.path.join(_LOCAL_MODEL_DIR,model_name.split('/')[-1])
        if os.path.isdir(local_path):#如果这是一个文件夹目录
            model_name=local_path   # 使用本地模型
            _embedding=HuggingFaceEmbeddings(
                model_name=model_name,
                model_kwargs={'device':'cpu'},
                encode_kwargs={'normalize_embeddings':True}  # 是否L2归一化 提高搜索效果
                )
    return _embedding



