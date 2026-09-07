"""
应用配置管理
"""
import os
from pydantic_settings import BaseSettings
from typing import List



'''--------------继承BaseSettings表示会自动加载.env里面的变量
    --------------同名的则会覆盖下面的值
'''
class Settings(BaseSettings):
    APP_NAME: str = "LegalMind"
    DEBUG: bool = False
    CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://localhost:3000"]
    ALLOWED_ORIGINS: str = "http://localhost:5173"
    
    # 认证配置
    SECRET_KEY: str = "secret-key"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    
    # 数据库配置（后续章节会添加更多配置项）
    DATABASE_URL: str = "postgresql://user:passwod@localhost:5432/legal_db"
    REDIS_URL: str = "redis://localhost:6379/0"


      # 为每个字段添加明确的类型注解，包括默认值
    LLM_PROVIDER: str = "deepseek"
    LLM_MODEL: str = ""  # 留空则用 model_client.PROVIDER_CONFIG 中该 provider 的默认模型，可显式覆盖
    LLM_API_KEY: str = ""
    LLM_TEMPERATURE: float = 0.7      # 浮点数用 float
    LLM_MAX_TOKENS: int = 4096        # 整数用 int


    # Embedding配置
    EMBEDDING_PROVIDER :str='huggingface'
    EMBEDDING_MODEL:str ='BAAI/bge-small-zh'
    EMBEDDING_DIMENSION :int=512

    # 向量库配置
    VECTOR_STORE:str ='chroma'
    VECTOR_STORE_PATH :str= './data/chroma'

    # RAG配置
    RAG_TOP_K: int = 5                      # 检索时返回的文档数量（Top-K）
    RAG_SCORE_THRESHOLD: float = 0.45       # 向量检索相关性阈值：Chroma 余弦距离 < 阈值才保留（距离越小越相关，>= 阈值视为无关丢弃）
    RERANK_ENABLED: bool = True             # 是否启用重排序（对检索结果再次排序优化）

    
    class Config:
        env_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
        case_sensitive = True
        extra = "ignore"  # 允许 .env 中有未定义的变量，后续章节会逐步添加

settings = Settings()

 
