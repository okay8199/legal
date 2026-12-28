"""
Redis 异步客户端与单次退出登录 Token 黑名单管理

注意：
- 改密全局会话吊销由 PostgreSQL 的 users.token_version 负责；
- Redis 仅负责单次主动退出的 auth:blacklist:{token_id} 黑名单（TTL = Token 剩余有效期）；
- 离线单元测试可通过 enable_memory_blacklist() 注入内存钩子，优先级高于 DEBUG=False 未初始化检查。
"""
import logging
import time
from typing import Dict, Optional

import redis.asyncio as redis_async
from redis.exceptions import RedisError
from fastapi import HTTPException

from app.config import settings

logger = logging.getLogger(__name__)

BLACKLIST_PREFIX = "auth:blacklist:"

_redis_client: Optional[redis_async.Redis] = None
# 离线测试钩子：非 None 时读写走进程内字典 {token_id: monotonic_expire_ts}，优先级高于 _redis_client
_memory_blacklist: Optional[Dict[str, float]] = None


def enable_memory_blacklist() -> Dict[str, float]:
    """启用内存黑名单测试钩子（供离线单元测试使用，无需启动 Redis 或 lifespan）。"""
    global _memory_blacklist
    _memory_blacklist = {}
    return _memory_blacklist


def disable_memory_blacklist() -> None:
    """关闭内存黑名单测试钩子。"""
    global _memory_blacklist
    _memory_blacklist = None


async def init_redis() -> None:
    """初始化 Redis 连接池并显式 ping（2 秒超时，防止 Windows 下未启动 Redis 时卡顿 20s+）。"""
    global _redis_client
    client = redis_async.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    try:
        await client.ping()
        _redis_client = client
        logger.info("Redis 连接就绪: %s", settings.REDIS_URL)
    except Exception as e:
        try:
            await client.aclose()
        except Exception:
            pass
        _redis_client = None
        if settings.DEBUG:
            logger.warning("Redis 连接不可用 (%s)，DEBUG 模式下单次退出黑名单将降级放行", e)
        else:
            raise RuntimeError(
                f"Redis 连接失败 ({settings.REDIS_URL}): {e}。"
                "请启动 Redis 服务，或在本地调试时设置 DEBUG=true。"
            ) from e


async def close_redis() -> None:
    """关闭 Redis 连接。"""
    global _redis_client
    if _redis_client is not None:
        try:
            await _redis_client.aclose()
        except Exception:
            logger.exception("关闭 Redis 连接出错")
        finally:
            _redis_client = None


async def blacklist_token(token_id: str, ttl_seconds: int) -> None:
    """将指定 token_id 加入黑名单，TTL 到期后自动清理。"""
    if not token_id:
        return
    ttl = max(1, int(ttl_seconds))

    # 1. 内存测试钩子最高优先级（无需跑 lifespan，不受 DEBUG=False 限制）
    if _memory_blacklist is not None:
        _memory_blacklist[token_id] = time.monotonic() + ttl
        return

    # 2. 真实 Redis 客户端
    if _redis_client is not None:
        try:
            await _redis_client.set(f"{BLACKLIST_PREFIX}{token_id}", "1", ex=ttl)
            return
        except RedisError as e:
            if settings.DEBUG:
                logger.warning("写入 Redis 黑名单失败 (%s)，DEBUG 模式下忽略", e)
                return
            logger.error("写入 Redis 黑名单失败: %s", e)
            raise HTTPException(status_code=503, detail="认证状态服务暂不可用")

    # 3. Redis 未初始化
    if settings.DEBUG:
        logger.warning("Redis 未初始化，DEBUG 模式下跳过黑名单写入")
        return
    raise HTTPException(status_code=503, detail="认证状态服务未就绪")


async def is_token_blacklisted(token_id: str) -> bool:
    """检查 token_id 是否已在黑名单中。"""
    if not token_id:
        return False

    # 1. 内存测试钩子最高优先级
    if _memory_blacklist is not None:
        exp_ts = _memory_blacklist.get(token_id)
        if exp_ts is None:
            return False
        if time.monotonic() >= exp_ts:
            _memory_blacklist.pop(token_id, None)
            return False
        return True

    # 2. 真实 Redis 客户端
    if _redis_client is not None:
        try:
            exists = await _redis_client.exists(f"{BLACKLIST_PREFIX}{token_id}")
            return bool(exists)
        except RedisError as e:
            if settings.DEBUG:
                logger.warning("读取 Redis 黑名单失败 (%s)，DEBUG 模式下按未拉黑降级放行", e)
                return False
            logger.error("读取 Redis 黑名单失败: %s", e)
            raise HTTPException(status_code=503, detail="认证状态服务暂不可用")

    # 3. Redis 未初始化
    if settings.DEBUG:
        return False
    raise HTTPException(status_code=503, detail="认证状态服务未就绪")
