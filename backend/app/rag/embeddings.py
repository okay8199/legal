import os
import logging
from langchain_huggingface import HuggingFaceEmbeddings
from app.config import settings

logger = logging.getLogger(__name__)

# 定位本地模型目录：backend/models（不入库，新环境可能不存在）
_LOCAL_MODEL_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'models'
)

_embedding = None


def get_embeddings():
    """返回全局 Embedding 实例。

    优先使用 backend/models 下的本地模型；目录不存在时回退到 settings.EMBEDDING_MODEL
    （首次使用会从 HuggingFace 下载）。绝不能返回 None：Chroma 拿到 None 会改用自带的
    英文默认模型（384 维），与已有 512 维集合对不上，查询直接报维度错误。
    """
    global _embedding
    if _embedding is None:
        model_name = settings.EMBEDDING_MODEL
        # backend/models/BAAI/bge-small-zh
        local_path = os.path.join(_LOCAL_MODEL_DIR, model_name.split('/')[-1])
        if os.path.isdir(local_path):
            model_name = local_path  # 使用本地模型
        else:
            logger.warning(
                "本地模型目录不存在：%s，回退为从 HuggingFace 加载 %s（首次使用会联网下载）。"
                "如需离线运行，请把模型下载到上述目录。",
                local_path, settings.EMBEDDING_MODEL,
            )
        _embedding = HuggingFaceEmbeddings(
            model_name=model_name,
            model_kwargs={'device': 'cpu'},
            encode_kwargs={'normalize_embeddings': True}  # L2 归一化，提高搜索效果
        )
    return _embedding
