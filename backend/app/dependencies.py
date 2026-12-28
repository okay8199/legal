"""
依赖注入 — 从请求头解析 JWT Token 获取当前用户，并校验：
1. Redis 单次退出黑名单
2. 用户是否存在及 is_activate 启用状态
3. users.token_version 令牌版本号（改密后全局吊销旧 Token）
"""
import uuid
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError

from app.config import settings
from app.db.redis import is_token_blacklisted
from app.models.User import User
from app.utils.security import extract_token_id


security = HTTPBearer(auto_error=False)


async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """
    从请求头中提取 JWT Token 并验证用户身份与令牌状态
    """
    if credentials is None:
        raise HTTPException(status_code=401, detail="未登录")

    token = credentials.credentials

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
        user_id = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="无效token")
    except JWTError:
        raise HTTPException(status_code=401, detail="无效token")

    try:
        parsed_user_id = uuid.UUID(str(user_id))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=401, detail="无效token")

    token_id = extract_token_id(token, payload)

    # 1. 校验单次退出登录 Redis 黑名单
    if await is_token_blacklisted(token_id):
        raise HTTPException(status_code=401, detail="登录凭证已失效，请重新登录")

    # 2. 查询数据库用户并校验激活状态
    user = await User.get_or_none(id=parsed_user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="用户不存在")

    if not user.is_activate:
        raise HTTPException(
            status_code=403,
            detail="账号已被禁用，请联系管理员",
            headers={"X-Auth-Error": "ACCOUNT_DISABLED"},
        )

    # 3. 校验令牌版本号（改密递增 token_version 后所有旧 Token 立即失效）
    try:
        token_ver = int(payload.get("ver", 0))
    except (ValueError, TypeError):
        raise HTTPException(status_code=401, detail="无效token")

    if token_ver != (user.token_version or 0):
        raise HTTPException(status_code=401, detail="登录凭证已失效，请重新登录")

    return {
        "user_id": str(user.id),
        "username": user.username,
        "role": user.role or "user",
        "token_id": token_id,
        "exp": payload.get("exp"),
    }


async def require_admin(user=Depends(get_current_user)):
    """管理员角色校验依赖：普通用户访问返回 403（不带 ACCOUNT_DISABLED 头，不踢下线）。"""
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可执行此操作")
    return user
