"""
应用配置管理
"""
import os
from pydantic import model_validator
from pydantic_settings import BaseSettings
from typing import List

# backend 目录（config.py 位于 backend/app/ 下），相对路径一律以此为基准解析，
# 避免「相对启动目录」导致同一份代码在不同 cwd 下连到不同的向量库
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))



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
    VECTOR_STORE_PATH :str= './data/chroma'   # 相对路径会锚定到 backend 目录（见下方 model_validator）

    # RAG配置
    RAG_TOP_K: int = 5                      # 检索时返回的文档数量（Top-K）
    # 向量检索相关性阈值：Chroma 余弦距离（= 1 - 余弦相似度，范围 [0, 2]）< 阈值才保留，
    # >= 阈值视为无关丢弃。前提是集合空间为 cosine（vector_store.py 已显式指定）。
    # 0.3 为种子数据小样本实测的起点（相关案例 <= 0.18，跨主题 0.22~0.30，无关 >= 0.33），接真实语料后需重调。
    RAG_SCORE_THRESHOLD: float = 0.3
    RERANK_ENABLED: bool = True             # 是否启用重排序（对检索结果再次排序优化）

    @model_validator(mode="after")
    def _anchor_relative_paths(self):
        '''把相对路径锚定到 backend 目录，使其不随启动目录变化'''
        if not os.path.isabs(self.VECTOR_STORE_PATH):
            self.VECTOR_STORE_PATH = os.path.normpath(os.path.join(BACKEND_DIR, self.VECTOR_STORE_PATH))
        return self

    
    class Config:
        env_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
        case_sensitive = True
        extra = "ignore"  # 允许 .env 中有未定义的变量，后续章节会逐步添加

settings = Settings()

# 代码默认值 / .env.example 里的示例密钥：非调试模式下不允许拿它们启动服务
PLACEHOLDER_SECRETS = {"secret-key", "change-me", "changeme", "your-secret-key", "please-change-me"}


def assert_secret_key_configured(current: "Settings" = None) -> None:
    """服务启动前检查密钥：仍是示例值（或为空）时拒绝启动。

    用示例密钥签发的 JWT 谁都能伪造。检查放在启动处而不是 Settings 里，
    是为了让离线测试、建索引脚本这类不依赖 .env 的场景照常 import 配置。
    """
    current = current or settings
    if current.DEBUG:
        return   # 本地调试可显式放开
    key = (current.SECRET_KEY or "").strip().lower()
    if not key or key in PLACEHOLDER_SECRETS:
        raise RuntimeError(
            "SECRET_KEY 未配置或仍是示例值，服务拒绝启动。"
            "请在 backend/.env 的 SECRET_KEY 填一个随机密钥"
            "（可用 python -c \"import secrets; print(secrets.token_hex(32))\" 生成）；"
            "仅本地调试时可设置 DEBUG=true 跳过此检查。"
        )

