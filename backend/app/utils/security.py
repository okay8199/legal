'''安全工具'''
import hashlib
import secrets
from jose import jwt
from datetime import datetime, timedelta, timezone
from app.config import settings

def get_password_hash(password: str) -> str:
    '''生成密码的哈希值：随机盐+PBKDF2-SHA256'''
    salt=secrets.token_hex(16)      # 生成16字节的随机盐
    # 哈希计算:100000次加密 防止轻易破解
    hasded=hashlib.pbkdf2_hmac('sha256', password.encode(),
                               salt.encode(), 100000)

    return  f'{salt}${hasded.hex()}'



def verify_password(plain_password: str, hashed_password: str) -> bool:
    '''验证密码'''
    #拆分盐和加密后的密码
    salt, stored_hash = hashed_password.split('$',1)
    #将盐再一次加密，若和上面加密后的密码一致，则说明密码正确
    computed = hashlib.pbkdf2_hmac('sha256', plain_password.encode(),
                                          salt.encode(), 100000)
    return computed.hex() == stored_hash



def create_access_token(data: dict, expires_delta: timedelta = None) -> str:
    """
    签发 JWT Token（用于用户身份认证）
    """
    to_encode = data.copy()                      # 复制原始 payload 数据，避免污染原字典
    expire = datetime.now(timezone.utc) + (      # 计算过期时间：当前UTC时间 + 有效期
        expires_delta or timedelta(minutes=1440) # 默认 1440 分钟 = 24 小时
    )
    to_encode.update({"exp": expire})            # 添加标准 JWT 过期时间字段 "exp"
    
    # 使用 HS256 对称加密算法签发 Token，密钥从 settings.SECRET_KEY 读取
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm="HS256")