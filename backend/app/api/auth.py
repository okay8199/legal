'''用户注册、登录、注销与账号管理 API'''
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from tortoise.exceptions import IntegrityError

from app.config import settings
from app.db.redis import blacklist_token
from app.dependencies import get_current_user
from app.models.User import User
from app.utils.security import create_access_token, get_password_hash, verify_password

router = APIRouter()


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    email: str = Field(..., min_length=3, max_length=255)
    nickname: str = Field('', max_length=255)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = 'bearer'
    username: str
    nickname: str
    role: str = 'user'


class UserProfileResponse(BaseModel):
    id: str
    username: str
    email: str
    nickname: str
    role: str = 'user'
    created_at: Optional[str] = None


class UpdateProfileRequest(BaseModel):
    nickname: Optional[str] = Field(None, max_length=255)
    email: Optional[str] = Field(None, max_length=255)


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


def _issue_user_token(user: User) -> str:
    return create_access_token(
        data={'sub': str(user.id), 'ver': user.token_version or 0},
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )


def _to_profile_response(user: User) -> UserProfileResponse:
    return UserProfileResponse(
        id=str(user.id),
        username=user.username,
        email=user.email,
        nickname=user.nickname,
        role=user.role or 'user',
        created_at=user.created_at.isoformat() if user.created_at else None,
    )


'''---------------注册------------------'''
@router.post('/register', response_model=TokenResponse)
async def register(req: RegisterRequest):
    username = req.username.strip()
    email = req.email.strip()
    if not username:
        raise HTTPException(status_code=400, detail='用户名不能为空')
    if not email or '@' not in email:
        raise HTTPException(status_code=400, detail='邮箱格式不正确')

    if await User.filter(username=username).exists():
        raise HTTPException(status_code=400, detail='用户已存在')

    if await User.filter(email=email).exists():
        raise HTTPException(status_code=400, detail='邮箱已存在')

    nickname = (req.nickname or '').strip() or username

    try:
        user = await User.create(
            username=username,
            email=email,
            nickname=nickname,
            hashed_password=get_password_hash(req.password),
            is_activate=True,
            role='user',
            token_version=0,
        )
    except IntegrityError:
        if await User.filter(username=username).exists():
            raise HTTPException(status_code=400, detail='用户已存在')
        raise HTTPException(status_code=400, detail='邮箱已存在')

    token = _issue_user_token(user)
    return TokenResponse(
        access_token=token,
        token_type='bearer',
        nickname=nickname,
        username=username,
        role=user.role or 'user',
    )


'''------------------登录-------------------'''
@router.post('/login', response_model=TokenResponse)
async def login(req: LoginRequest):
    user = await User.get_or_none(username=req.username)
    # 先校验用户名与密码，防止通过不同错误码枚举未激活/禁用用户名
    if not user or not verify_password(req.password, user.hashed_password):
        raise HTTPException(status_code=401, detail='用户名或密码错误')

    if not user.is_activate:
        raise HTTPException(
            status_code=403,
            detail='账号已被禁用，请联系管理员',
            headers={'X-Auth-Error': 'ACCOUNT_DISABLED'},
        )

    token = _issue_user_token(user)
    return TokenResponse(
        access_token=token,
        token_type='bearer',
        nickname=user.nickname,
        username=user.username,
        role=user.role or 'user',
    )


'''------------------注销（单 Token 拉黑）-------------------'''
@router.post('/logout')
async def logout(user=Depends(get_current_user)):
    now_ts = int(datetime.now(timezone.utc).timestamp())
    raw_exp = user.get('exp')
    try:
        exp_ts = int(raw_exp) if raw_exp is not None else (now_ts + settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    except (ValueError, TypeError):
        exp_ts = now_ts + settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    ttl = max(1, exp_ts - now_ts)
    await blacklist_token(user.get('token_id', ''), ttl)
    return {'message': '已退出登录'}


'''------------------获取个人资料-------------------'''
@router.get('/me', response_model=UserProfileResponse)
async def get_profile(user=Depends(get_current_user)):
    user_obj = await User.get(id=user['user_id'])
    return _to_profile_response(user_obj)


'''------------------修改个人资料-------------------'''
@router.patch('/me', response_model=UserProfileResponse)
async def update_profile(req: UpdateProfileRequest, user=Depends(get_current_user)):
    user_obj = await User.get(id=user['user_id'])

    if req.nickname is not None:
        new_nickname = req.nickname.strip()
        if not new_nickname:
            raise HTTPException(status_code=400, detail='昵称不能为空')
        user_obj.nickname = new_nickname

    if req.email is not None:
        new_email = req.email.strip()
        if not new_email or '@' not in new_email:
            raise HTTPException(status_code=400, detail='邮箱格式不正确')
        if await User.filter(email=new_email).exclude(id=user_obj.id).exists():
            raise HTTPException(status_code=400, detail='邮箱已存在')
        user_obj.email = new_email

    try:
        await user_obj.save()
    except IntegrityError:
        raise HTTPException(status_code=400, detail='邮箱已存在')

    return _to_profile_response(user_obj)


'''------------------修改密码（递增 token_version 全局吊销旧凭证）-------------------'''
@router.post('/change-password')
async def change_password(req: ChangePasswordRequest, user=Depends(get_current_user)):
    user_obj = await User.get(id=user['user_id'])

    if not verify_password(req.old_password, user_obj.hashed_password):
        raise HTTPException(status_code=400, detail='当前密码不正确')

    if req.new_password == req.old_password:
        raise HTTPException(status_code=400, detail='新密码不能与当前密码相同')

    user_obj.hashed_password = get_password_hash(req.new_password)
    user_obj.token_version = (user_obj.token_version or 0) + 1
    await user_obj.save()

    return {'message': '密码修改成功，请重新登录'}
