"""
LangGraph 对话记忆持久化（checkpointer）
使用 AsyncPostgresSaver 将对话状态按 thread_id 持久化到 PostgreSQL，
实现跨轮次、跨进程重启的对话记忆。
复用 settings.DATABASE_URL（标准 postgresql:// 格式）。


psycopg_pool.AsyncConnectionPool：数据库连接池，
负责高效管理 PostgreSQL 连接，避免每次操作都重新建立连接。
通过 conninfo 连接数据库，用 max_size 控制最大连接数。

langgraph.checkpoint.postgres.aio.AsyncPostgresSaver：
LangGraph 的检查点保存器，专门用于将对话状态持久化到 PostgreSQL。
它依赖连接池执行 SQL，
并在 setup() 时自动创建 checkpoints 等数据表。
"""
from psycopg_pool import AsyncConnectionPool
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from app.config import settings

_pool:AsyncConnectionPool |None = None
_checkpointer: AsyncPostgresSaver | None = None

async def init_checkpointer() -> AsyncPostgresSaver:
    """
    初始化 checkpointer：创建连接池 + 幂等建表。
    在 lifespan startup 调用。
    """
    global _pool, _checkpointer
    if _checkpointer is not None:
        return _checkpointer

    # open=False：必须在事件循环内显式 await pool.open()
    # autocommit=True：CREATE INDEX CONCURRENTLY 不能在事务块内执行
    _pool = AsyncConnectionPool(conninfo=settings.DATABASE_URL,
                                 max_size=20, open=False,
                                 kwargs={'autocommit': True})
    await _pool.open()

    _checkpointer = AsyncPostgresSaver(conn=_pool)
    # 幂等：创建 checkpoints / checkpoint_blobs / checkpoint_writes 表
    await _checkpointer.setup()  

    return _checkpointer


def get_checkpointer() -> AsyncPostgresSaver:
    """
    获取 checkpointer 单例，供 LangGraph 编译图时使用。
    必须在 init_checkpointer() 之后调用。
    """
    if _checkpointer is None:
        raise RuntimeError("Checkpointer 尚未初始化，请在应用启动时调用 init_checkpointer()")
    return _checkpointer


async def close_checkpointer() -> None:
    """
    关闭连接池，释放资源。
    在 lifespan shutdown 时调用，确保应用退出时正确清理数据库连接。
    """
    global _pool, _checkpointer
    if _pool is not None:
        await _pool.close()  # 关闭连接池，释放所有数据库连接
    _pool = None      # 清空全局连接池引用
    _checkpointer = None  # 清空全局 checkpointer 引用