"""
依赖注入 — 从请求头解析 JWT Token 获取当前用户
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from app.config import settings
from app.models.User import User


# 实例化 HTTPBearer 认证类
# auto_error=False 表示如果没有提供认证信息时不会自动抛出 401 异常，而是返回 None，
# 这样可以在函数内部自定义更详细的错误处理逻辑
security = HTTPBearer(auto_error=False)

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """
    从请求头中提取 JWT Token 并验证用户身份
    作为 FastAPI 的依赖注入函数，用于保护需要登录的接口
    """
    # 如果请求头中没有 Authorization: Bearer <token>，则 credentials 为 None
    if credentials is None:
        raise HTTPException(status_code=401, detail="未登录")

    # 提取 Bearer 认证中的 token 字符串（去掉 "Bearer " 前缀后的部分）
    token = credentials.credentials

    try:
        # 使用密钥解析 JWT Token，验证签名并提取 payload 数据
        # algorithms=["HS256"] 指定只接受 HS256 算法签名的 Token
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])

        # 从 payload 中获取用户 ID（登录时签发 Token 时存入的 "sub" 字段）
        user_id = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="无效token")

    except JWTError:
        # Token 解析失败（过期、签名错误、格式错误等），抛出 401
        raise HTTPException(status_code=401, detail="无效token")

    # 从数据库查询该用户是否存在
    user = await User.get_or_none(id=user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="用户不存在")

    # 返回用户信息，供后续接口使用（建议直接返回 user 对象，或者 user.id + user.username）
    return {'user_id': user_id, 'username': user.username}