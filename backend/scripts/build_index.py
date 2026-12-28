"""
将 PostgreSQL 中的案例数据按统一中文分块规则导入 ChromaDB 向量库
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from app.db.database import init_db, close_db
from app.service.knowledge_service import reindex_all_knowledge


async def build_index():
    await init_db()
    try:
        stats = await reindex_all_knowledge()
        if stats["indexed_cases"] == 0:
            print("数据库中没有案例，请先运行 seed_case.py 或通过管理后台上传文档")
            return
        print(
            f"已导入 {stats['indexed_cases']} 条案例，共生成 {stats['total_chunks']} 个向量分块"
        )
    finally:
        await close_db()


if __name__ == "__main__":
    print("🚀 开始构建向量索引...")
    asyncio.run(build_index())
