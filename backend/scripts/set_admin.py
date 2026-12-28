"""
运维脚本：将指定用户设置为管理员或撤销管理员权限

用法：
  python scripts/set_admin.py <username>          # 设为 admin
  python scripts/set_admin.py <username> --revoke # 降级为 user
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from app.db.database import init_db, close_db
from app.models.User import User


async def set_role(username: str, target_role: str):
    await init_db()
    try:
        user = await User.get_or_none(username=username)
        if user is None:
            print(f"错误：用户 '{username}' 不存在")
            sys.exit(1)
        user.role = target_role
        await user.save()
        print(f"成功：用户 '{username}' 角色已更新为 '{user.role}'")
    finally:
        await close_db()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python scripts/set_admin.py <username> [--revoke]")
        sys.exit(1)
    uname = sys.argv[1].strip()
    role = "user" if "--revoke" in sys.argv[2:] else "admin"
    asyncio.run(set_role(uname, role))
