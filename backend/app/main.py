import sys
import os
import asyncio
from contextlib import asynccontextmanager


# Windows 上 psycopg（AsyncPostgresSaver）的 async 模式需要 SelectorEventLoop。
# uvicorn 在 Windows 默认通过 loop_factory 使用 ProactorEventLoop——而 loop_factory
# 优先于全局 event_loop_policy，故仅设 policy 无效。这里直接 patch uvicorn 的
# loop factory 强制返回 SelectorEventLoop。本模块在 uvicorn Config.load() 阶段被
# import，早于 Server.run() 的 get_loop_factory()，时机满足（reload 子进程同理）。
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        import uvicorn.loops.asyncio as _uvicorn_aio
        _uvicorn_aio.asyncio_loop_factory = lambda use_subprocess=False: asyncio.SelectorEventLoop
    except ImportError:
        pass

from contextlib import asynccontextmanager
# 将 backend 目录添加到 Python 路径（必须放在最前面）
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings, assert_secret_key_configured
from app.db.database import init_db,close_db
from app.db.redis import init_redis, close_redis
from app.rag.vector_store import init_vector_store
from app.llm.checkpointer import init_checkpointer,close_checkpointer

# 密钥仍是示例值时不启动：否则任何人都能伪造登录凭证
assert_secret_key_configured()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI 生命周期"""
    await init_db()
    await init_redis()
    await init_vector_store()
    await init_checkpointer()
    #yield 是 Python 的生成器关键字，在 @asynccontextmanager 装饰器中用于分隔启动和关闭逻辑。
    yield
    await close_checkpointer()
    await close_redis()
    await close_db()
    


app = FastAPI(
    title='LegalMind API',
    description='智能法律咨询系统 API',
    version='0.1.0',
    lifespan=lifespan

)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get('/health')
async def health_check():
    return {
        'status': 'health',
        'version': '1.0.0'
    }

from app.api import auth,chat,documents,cases,admin
#将路由挂载到app上
app.include_router(auth.router,prefix='/api/auth',tags=['认证'])
app.include_router(chat.router,prefix='/api/chat',tags=['聊天'])
app.include_router(documents.router,prefix='/api/documents',tags=['文书'])
app.include_router(cases.router,prefix='/api/cases',tags=['案例'])
app.include_router(admin.router,prefix='/api/admin',tags=['管理后台'])

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)