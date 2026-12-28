'''安全工具'''
import hashlib
import secrets
import uuid
from jose import jwt
from datetime import datetime, timedelta, timezone
from app.config import settings


def get_password_hash(password: str) -> str:
    '''生成密码的哈希值：随机盐+PBKDF2-SHA256'''
    salt = secrets.token_hex(16)      # 生成16字节的随机盐
    # 哈希计算:100000次加密 防止轻易破解
    hashed = hashlib.pbkdf2_hmac(
        'sha256', password.encode('utf-8'), salt.encode('utf-8'), 100000
    )
    return f'{salt}${hashed.hex()}'


def verify_password(plain_password: str, hashed_password: str) -> bool:
    '''验证密码（常量时间比对，防御异常哈希格式）'''
    if not hashed_password or not isinstance(hashed_password, str) or '$' not in hashed_password:
        return False
    salt, stored_hash = hashed_password.split('$', 1)
    if not salt or not stored_hash:
        return False
    computed = hashlib.pbkdf2_hmac(
        'sha256', plain_password.encode('utf-8'), salt.encode('utf-8'), 100000
    )
    return secrets.compare_digest(computed.hex(), stored_hash)


def create_access_token(data: dict, expires_delta: timedelta = None) -> str:
    """
    签发 JWT Token（自动注入唯一令牌 ID jti 与过期时间 exp）
    """
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=1440)  # 默认 1440 分钟 = 24 小时
    )
    if not to_encode.get("jti"):
        to_encode["jti"] = uuid.uuid4().hex
    to_encode.update({"exp": expire})

    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm="HS256")


def extract_token_id(raw_token: str, payload: dict) -> str:
    """提取用于单次注销黑名单的唯一标识：优先取 jti，无 jti 的存量 Token 退化为 SHA-256 摘要"""
    jti = payload.get("jti") if isinstance(payload, dict) else None
    if jti and isinstance(jti, str):
        return jti
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
