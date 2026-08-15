'''用户登录注册'''
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from datetime import timedelta
from app.utils.security import create_access_token, get_password_hash, verify_password
from app.config import settings
from app.models.User import User

router=APIRouter()

#注册的请求体
class RegisterRequest(BaseModel):
    username: str
    password: str
    email: str
    nickname: str=''

#登录的请求体
class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str='bearer'
    username:str
    nickname:str



'''---------------注册------------------'''
@router.post('/register',response_model=TokenResponse)
async def register(req: RegisterRequest):
    if await User.filter(username=req.username).exists():
        raise HTTPException(status_code=400, detail='用户已存在')

    if await User.filter(email=req.email).exists():
        raise HTTPException(status_code=400, detail='邮箱已存在')

    nickname=req.nickname or req.username

    user=await User.create(
        username=req.username,
        email=req.email,
        nickname=nickname,
        hashed_password=get_password_hash(req.password),
        is_activate=True,
    )
    #用户创建成功后 生成token
    token=create_access_token(data={'sub':str(user.id)},
                              # 设置token过期时间
                              expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
                              )

    return TokenResponse(access_token=token,
                         token_type='bearer',
                         nickname=nickname,
                         username=req.username
)


'''------------------登录-------------------'''
@router.post("/login",response_model=TokenResponse)
async def login(req:LoginRequest):

    user=await User.get_or_none(username=req.username)
    #如果没有用户或者验证密码不正确
    if not user or not verify_password(req.password,user.hashed_password):
        raise HTTPException(status_code=401,detail="用户名或密码错误")

    token=create_access_token(data={'sub':str(user.id)},
                                  # 设置token过期时间
                                  expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
                                  )
    return TokenResponse(access_token=token,
                         token_type='bearer',
                         nickname=user.nickname,
                         username=req.username
)