'''用户数据模型'''

from tortoise import fields
from tortoise.models import Model



class User(Model):
    '''用户模型'''
    id=fields.UUIDField(pk=True)
    username=fields.CharField(max_length=255,unique=True,description="用户名")
    hashed_password=fields.CharField(max_length=255,description="密码")
    email=fields.CharField(max_length=255,unique=True,description="邮箱")
    is_activate=fields.BooleanField(default=False,description="是否激活")
    nickname=fields.CharField(max_length=255,description="昵称")
    role=fields.CharField(max_length=20,default="user",description="用户角色: user / admin")
    token_version=fields.IntField(default=0,description="令牌版本号（改密递增以全局吊销旧Token）")
    created_at=fields.DatetimeField(auto_now_add=True,description="创建时间")
    updated_at=fields.DatetimeField(auto_now=True,description="更新时间")

    class Meta:
        table="users"