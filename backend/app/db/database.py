'''数据库连接管理 --Tortoise ORM'''

from tortoise import Tortoise

from app.config import settings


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

    await Tortoise.generate_schemas(safe=True)#生成数据库表


async def close_db():
    await Tortoise.close_connections()