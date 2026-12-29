'''聊天数据模型'''

from tortoise import fields
from tortoise.models import Model

## 场景1：获取会话列表（只需要会话信息，不需要消息内容）
class ChatSession(Model):
    id=fields.IntField(pk=True)
    user=fields.ForeignKeyField('models.User',related_name='chat_sessions',on_delete=fields.CASCADE)
    session_id=fields.CharField(max_length=100,unique=True,description='会话ID')
    title=fields.CharField(max_length=120,null=True,description='自定义会话标题')
    is_pinned=fields.BooleanField(default=False,description='是否置顶')
    is_archived=fields.BooleanField(default=False,description='是否归档')
    created_at=fields.DatetimeField(auto_now_add=True,description='创建时间')
    # 不使用 auto_now=True：use_tz=False 时 Tortoise 会用宿主机本地时区覆盖写入值，
    # 与 PostgreSQL(UTC) 的 created_at 差 8 小时；由业务层统一写入 naive UTC
    updated_at=fields.DatetimeField(null=True,description='最后更新时间')

    class Meta:
        table='chat_session'


## 场景2：获取某个会话的所有消息
class ChatMessageRecord(Model):
    id = fields.IntField(pk=True)
    chat_session = fields.ForeignKeyField("models.ChatSession",
                                           related_name="messages",
                                             on_delete=fields.CASCADE)
    role = fields.CharField(max_length=20)
    content = fields.TextField()
    # 回答引用的案例（标题/案号/法院/日期）；老数据为空
    sources = fields.JSONField(null=True, description='引用来源')
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table='chat_message'