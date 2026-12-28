'''数据库连接管理 --Tortoise ORM'''

import logging
from tortoise import Tortoise

from app.config import settings

logger = logging.getLogger(__name__)

# 老库需要补的列：(表, 列, 列定义)。
# generate_schemas 只建缺失的表、不会给已有的表加列：
# 模型里新增字段后，老库必须在启动时补上，否则读写这个字段都会报「列不存在」
NEW_COLUMNS = [
    ("chat_message", "sources", "JSONB"),     # 回答的引用来源持久化
    ("chat_session", "title", "VARCHAR(120)"),  # 会话自定义标题
    ("chat_session", "is_pinned", "BOOLEAN NOT NULL DEFAULT FALSE"),  # 会话置顶
    ("chat_session", "is_archived", "BOOLEAN NOT NULL DEFAULT FALSE"),  # 会话归档
    ("chat_session", "updated_at", "TIMESTAMP"),  # 会话最后活跃时间
    ("users", "token_version", "INTEGER NOT NULL DEFAULT 0"),  # 改密递增令牌版本号
    ("users", "role", "VARCHAR(20) NOT NULL DEFAULT 'user'"),  # 用户角色 (user / admin)
    ("generated_documents", "query", "TEXT"), # 文书生成原始需求描述
    ("cases", "source_filename", "VARCHAR(255)"),  # 知识库上传原始文件名
    ("cases", "chunk_count", "INTEGER NOT NULL DEFAULT 0"),  # 向量库分块数
    ("cases", "uploaded_by", "UUID"),         # 上传管理员 ID
]

NEW_INDEXES = [
    (
        "generated_documents",
        "idx_generated_docs_user_created",
        'CREATE INDEX IF NOT EXISTS "idx_generated_docs_user_created" '
        'ON "generated_documents" ("user_id", "created_at" DESC)',
    ),
]


async def init_db():
    db_url=settings.DATABASE_URL
    #异步：Tortoise使用postgres://user:password@host:port/database_name
    if db_url.startswith("postgresql://"):
        db_url=db_url.replace("postgresql://","postgres://")

    await Tortoise.init(
        db_url=db_url,
        modules={"models": ["app.models.User", "app.models.Case",
                            'app.models.chat','app.models.document'
                            ]},
        use_tz=False,        #windows下 不使用时区 避免报错
        _enable_global_fallback=True
    )

    # 先给已有的表补列、再建缺失的表：
    # 顺序反过来时，带字段说明的模型会让 generate_schemas 在老库上直接报错
    await upgrade_schema()
    await Tortoise.generate_schemas(safe=True)#生成数据库表
    await ensure_indexes()


async def upgrade_schema():
    """给已经存在的表补上后来新增的列（全新库的表由 generate_schemas 连列一起建）。"""
    conn=Tortoise.get_connection("default")
    if conn.capabilities.dialect!="postgres":
        return  # 目前只支持 PostgreSQL 部署（见 docker-compose.yml）
    for table,column,definition in NEW_COLUMNS:
        existing=await conn.execute_query_dict(
            f"SELECT 1 FROM information_schema.tables "
            f"WHERE table_schema = current_schema() AND table_name = '{table}'"
        )
        if not existing:
            continue    # 表还没建，交给 generate_schemas
        try:
            await conn.execute_query(
                f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {definition}'
            )
        except Exception:
            logger.exception("数据库表结构升级失败: %s.%s", table, column)
    await ensure_indexes()


async def ensure_indexes():
    """幂等创建 PostgreSQL 复合排序索引（兼顾老库升级与新库建表后）。"""
    conn = Tortoise.get_connection("default")
    if conn.capabilities.dialect != "postgres":
        return
    for table, idx_name, ddl in NEW_INDEXES:
        existing = await conn.execute_query_dict(
            f"SELECT 1 FROM information_schema.tables "
            f"WHERE table_schema = current_schema() AND table_name = '{table}'"
        )
        if not existing:
            continue
        try:
            await conn.execute_query(ddl)
        except Exception:
            logger.exception("数据库索引创建失败: %s (%s)", table, idx_name)


async def close_db():
    await Tortoise.close_connections()
