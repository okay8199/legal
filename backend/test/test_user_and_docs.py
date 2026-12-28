"""
用户体系、会话吊销与文书持久化全链路离线回归测试（无需外部 PostgreSQL / Redis / LLM API）：
1. 密码安全边界：异常哈希串防御、常量时间比对、超长/过短密码 422 拦截
2. is_activate 闭环：密码错误优先报 401 防枚举；禁用后登录报 403、存量 Token 访问接口立即报 403
3. Redis 单次注销黑名单：DEBUG=False 下内存钩子优先运行；单端退出不影响同账号其他设备；兼容无 jti 老 Token
4. token_version 改密全局吊销：改密后多设备存量 Token 全部 401；同一毫秒重新登录的新 Token 正常 200（无秒级误伤）
5. 个人资料读写：GET/PATCH /api/auth/me、自身原邮箱保持不冲突、他人已占用邮箱 400 拦截
6. 文书落库与历史接口：静态路由 (/templates, /history) 不被 /{doc_id} 遮蔽、非法 UUID 返 404 防 500、
   doc_references 裁剪至 <=300 字、流式落库异常隔离不污染正文、all_total 与筛选 total 分离、跨用户越权 404
"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from jose import jwt
from langchain_core.messages import AIMessageChunk
from tortoise import Tortoise

from app.config import settings
from app.api import auth, documents, chat
from app.db.redis import enable_memory_blacklist, disable_memory_blacklist
from app.models.User import User
from app.models.chat import ChatSession
from app.models.document import GeneratedDocument
from app.utils.security import verify_password, get_password_hash


def build_test_app() -> FastAPI:
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/auth")
    app.include_router(documents.router, prefix="/api/documents")
    app.include_router(chat.router, prefix="/api/chat")
    return app


async def init_memory_db():
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={"models": ["app.models.User", "app.models.Case", "app.models.chat", "app.models.document"]},
        use_tz=False,
    )
    await Tortoise.generate_schemas()


async def close_memory_db():
    await Tortoise.close_connections()


class FakeDocumentAgent:
    async def generate(self, document_type, params, query, references=None, feedback=None, history=""):
        return {
            "content": f"【{document_type}正文】需求：{query}",
            "document_type": document_type,
            "references": references or [],
        }

    async def astream_generate(self, document_type, params, query, references=None, feedback=None, history=""):
        for part in (f"【{document_type}流式】", f"原告：{params.get('原告', '未填')}；", f"案情：{query}"):
            yield AIMessageChunk(content=part)


class FakeRetrievalAgent:
    async def retrieve(self, query, top_k=3):
        long_text = "裁判文书全文内容" * 120  # 960 字，验证入库裁剪到 300 字
        return [
            {
                "id": f"case-{i}",
                "title": f"参考案例{i}",
                "case_number": f"(2025)京01民终{100 + i}号",
                "court": "北京市第一中级人民法院",
                "judgment_date": "2025-05-01",
                "summary": f"要旨{i}",
                "content": long_text,
                "extra_unused_field": "不应保留的冗余字段",
            }
            for i in range(1, 5)
        ]


async def test_security_and_validation(client: AsyncClient):
    # 1. verify_password 防御异常哈希串
    assert verify_password("123456", "") is False
    assert verify_password("123456", "malformed_hash_without_dollar") is False
    assert verify_password("123456", "$onlyhash") is False
    assert verify_password("123456", "onlysalt$") is False
    valid_hash = get_password_hash("CorrectPass123")
    assert verify_password("CorrectPass123", valid_hash) is True
    assert verify_password("WrongPass123", valid_hash) is False

    # 2. 密码过短 (<6) 与超长 (>128) 均被 Pydantic 422 拦截
    r_short = await client.post("/api/auth/register", json={
        "username": "u_short", "email": "short@test.com", "password": "12345"
    })
    assert r_short.status_code == 422, r_short.text

    r_long = await client.post("/api/auth/register", json={
        "username": "u_long", "email": "long@test.com", "password": "a" * 129
    })
    assert r_long.status_code == 422, r_long.text

    r_login_long = await client.post("/api/auth/login", json={
        "username": "u_long", "password": "a" * 129
    })
    assert r_login_long.status_code == 422, r_login_long.text

    # 3. 伪造 sub 非 UUID 的 JWT 访问受保护接口返回 401 而非 500
    bad_sub_token = jwt.encode({"sub": "not-a-uuid", "ver": 0}, settings.SECRET_KEY, algorithm="HS256")
    r_bad_sub = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {bad_sub_token}"})
    assert r_bad_sub.status_code == 401, r_bad_sub.text


async def test_is_activate_flow(client: AsyncClient):
    reg = await client.post("/api/auth/register", json={
        "username": "alice", "email": "alice@test.com", "password": "Password123", "nickname": "爱丽丝"
    })
    assert reg.status_code == 200, reg.text
    token = reg.json()["access_token"]

    # 正常状态可访问
    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["nickname"] == "爱丽丝"

    # 后台禁用账号
    user = await User.get(username="alice")
    user.is_activate = False
    await user.save()

    # 存量未过期 Token 立即被 403 拦截
    me_disabled = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_disabled.status_code == 403
    assert "禁用" in me_disabled.json()["detail"]

    # 登录时若密码错误，仍报 401（防止枚举禁用账号）
    login_wrong_pwd = await client.post("/api/auth/login", json={
        "username": "alice", "password": "WrongPassword"
    })
    assert login_wrong_pwd.status_code == 401

    # 登录时密码正确，报 403 禁用
    login_right_pwd = await client.post("/api/auth/login", json={
        "username": "alice", "password": "Password123"
    })
    assert login_right_pwd.status_code == 403
    assert "禁用" in login_right_pwd.json()["detail"]

    # 重新启用后恢复访问
    user.is_activate = True
    await user.save()
    me_restored = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_restored.status_code == 200


async def test_logout_blacklist_and_legacy_token(client: AsyncClient):
    # 模拟同一账号在两台设备登录（各自拥有独立 jti）
    r1 = await client.post("/api/auth/login", json={"username": "alice", "password": "Password123"})
    r2 = await client.post("/api/auth/login", json={"username": "alice", "password": "Password123"})
    t1, t2 = r1.json()["access_token"], r2.json()["access_token"]
    assert t1 != t2

    # 设备 1 主动退出
    out = await client.post("/api/auth/logout", headers={"Authorization": f"Bearer {t1}"})
    assert out.status_code == 200

    # 设备 1 旧 Token 立即 401，设备 2 不受影响仍为 200
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {t1}"})).status_code == 401
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {t2}"})).status_code == 200

    # 兼容升级前无 jti 字段的存量老 Token（退化为 sha256 摘要拉黑）
    user = await User.get(username="alice")
    legacy_token = jwt.encode({"sub": str(user.id)}, settings.SECRET_KEY, algorithm="HS256")
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {legacy_token}"})).status_code == 200
    assert (await client.post("/api/auth/logout", headers={"Authorization": f"Bearer {legacy_token}"})).status_code == 200
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {legacy_token}"})).status_code == 401


async def test_profile_and_token_version_password_change(client: AsyncClient):
    # 注册第二个用户 bob 用于验证邮箱冲突与后续越权隔离
    reg_bob = await client.post("/api/auth/register", json={
        "username": "bob", "email": "bob@test.com", "password": "BobPassword123"
    })
    assert reg_bob.status_code == 200

    r_login = await client.post("/api/auth/login", json={"username": "alice", "password": "Password123"})
    token_a1 = r_login.json()["access_token"]
    token_a2 = (await client.post("/api/auth/login", json={"username": "alice", "password": "Password123"})).json()["access_token"]

    # 修改资料：保持自己的邮箱不报错，改昵称成功
    patch_ok = await client.patch(
        "/api/auth/me",
        json={"nickname": "爱丽丝律师", "email": "alice@test.com"},
        headers={"Authorization": f"Bearer {token_a1}"},
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["nickname"] == "爱丽丝律师"

    # 改成 bob 的邮箱报 400
    patch_dup = await client.patch(
        "/api/auth/me",
        json={"email": "bob@test.com"},
        headers={"Authorization": f"Bearer {token_a1}"},
    )
    assert patch_dup.status_code == 400
    assert "邮箱已存在" in patch_dup.json()["detail"]

    # 修改密码校验：旧密码错 -> 400；新旧密码相同 -> 400
    assert (await client.post(
        "/api/auth/change-password",
        json={"old_password": "Wrong", "new_password": "NewPassword456"},
        headers={"Authorization": f"Bearer {token_a1}"},
    )).status_code == 400
    assert (await client.post(
        "/api/auth/change-password",
        json={"old_password": "Password123", "new_password": "Password123"},
        headers={"Authorization": f"Bearer {token_a1}"},
    )).status_code == 400

    # 正常修改密码 -> token_version 递增
    chg = await client.post(
        "/api/auth/change-password",
        json={"old_password": "Password123", "new_password": "NewPassword456"},
        headers={"Authorization": f"Bearer {token_a1}"},
    )
    assert chg.status_code == 200

    # 清空内存 Redis 黑名单，证明仅靠 users.token_version 即可全局作废两台设备的旧 Token
    mem_bl = enable_memory_blacklist()
    assert len(mem_bl) == 0
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_a1}"})).status_code == 401
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_a2}"})).status_code == 401

    # 关键验证：改密后同一毫秒立即用新密码重新登录，新 Token (ver=1) 绝不会被误判 401！
    relogin = await client.post("/api/auth/login", json={"username": "alice", "password": "NewPassword456"})
    assert relogin.status_code == 200
    new_token = relogin.json()["access_token"]
    me_after = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"})
    assert me_after.status_code == 200
    assert me_after.json()["nickname"] == "爱丽丝律师"


async def test_documents_persistence_routes_and_isolation(client: AsyncClient):
    orig_doc_agent = documents.DocumentAgent
    orig_get_retriever = documents.get_retrieval_agent
    documents.DocumentAgent = FakeDocumentAgent

    async def fake_get_retrieval():
        return FakeRetrievalAgent()

    documents.get_retrieval_agent = fake_get_retrieval

    try:
        alice_token = (await client.post("/api/auth/login", json={
            "username": "alice", "password": "NewPassword456"
        })).json()["access_token"]
        bob_token = (await client.post("/api/auth/login", json={
            "username": "bob", "password": "BobPassword123"
        })).json()["access_token"]
        alice_headers = {"Authorization": f"Bearer {alice_token}"}
        bob_headers = {"Authorization": f"Bearer {bob_token}"}

        # 1. 静态路由 /templates（免登公开）与 /history（鉴权）不被 /{doc_id} 遮蔽
        tpl_resp = await client.get("/api/documents/templates")
        assert tpl_resp.status_code == 200
        assert len(tpl_resp.json()["templates"]) == 5

        hist_empty = await client.get("/api/documents/history", headers=alice_headers)
        assert hist_empty.status_code == 200
        assert hist_empty.json()["total"] == 0
        assert hist_empty.json()["all_total"] == 0

        # 2. 非法 UUID 访问 /{doc_id} 返回 404 而非 500
        assert (await client.get("/api/documents/not-a-valid-uuid", headers=alice_headers)).status_code == 404
        assert (await client.delete("/api/documents/12345", headers=alice_headers)).status_code == 404

        # 3. 非流式生成落库 + 引用条数与 300 字摘录裁剪校验
        gen1 = await client.post(
            "/api/documents/generate",
            json={
                "document_type": "起诉状",
                "query": "被告拖欠货款10万元逾期未付",
                "params": {"原告": "甲公司", "被告": "乙公司"},
                "use_references": True,
            },
            headers=alice_headers,
        )
        assert gen1.status_code == 200, gen1.text
        gen1_data = gen1.json()
        doc1_id = gen1_data["id"]
        assert doc1_id is not None
        assert "甲公司" in gen1_data["title"]
        assert len(gen1_data["references"]) == 2
        assert len(gen1_data["references"][0]["content"]) == 300
        assert "extra_unused_field" not in gen1_data["references"][0]

        # 4. 流式生成落库 + SSE 事件校验
        stream_resp = await client.post(
            "/api/documents/generate/stream",
            json={
                "document_type": "律师函",
                "query": "限期七日结清设计服务尾款",
                "params": {"委托人": "丙工作室"},
                "use_references": True,
            },
            headers=alice_headers,
        )
        assert stream_resp.status_code == 200
        sse_lines = [line[6:] for line in stream_resp.text.splitlines() if line.startswith("data: ")]
        assert sse_lines[-1] == "[DONE]"
        parsed_events = [json.loads(x) for x in sse_lines[:-1]]
        streamed_text = "".join(ev.get("content", "") for ev in parsed_events)
        assert "【律师函流式】" in streamed_text
        meta_ev = next((ev for ev in parsed_events if "document_id" in ev), None)
        assert meta_ev is not None, parsed_events
        doc2_id = meta_ev["document_id"]
        ref_ev = next((ev for ev in parsed_events if "references" in ev), None)
        assert ref_ev and len(ref_ev["references"]) == 2
        assert len(ref_ev["references"][0]["content"]) == 300

        # 5. 流式落库异常隔离：模拟数据库写入抛异常，已输出的正文绝不能被追加「生成失败」
        orig_create = GeneratedDocument.create

        async def broken_create(*args, **kwargs):
            raise RuntimeError("模拟数据库落库瞬时故障")

        GeneratedDocument.create = broken_create
        try:
            err_stream_resp = await client.post(
                "/api/documents/generate/stream",
                json={"document_type": "答辩状", "query": "利息超标抗辩", "params": {}, "use_references": False},
                headers=alice_headers,
            )
            assert err_stream_resp.status_code == 200
            err_events = [
                json.loads(line[6:])
                for line in err_stream_resp.text.splitlines()
                if line.startswith("data: ") and line[6:] != "[DONE]"
            ]
            err_text = "".join(ev.get("content", "") for ev in err_events)
            assert "【答辩状流式】" in err_text
            assert "生成失败" not in err_text
            assert not any("document_id" in ev for ev in err_events)
        finally:
            GeneratedDocument.create = orig_create

        # 6. 历史列表筛选：total 为当前分类条数，all_total 保持该用户总条数不变
        hist_filtered = await client.get(
            "/api/documents/history",
            params={"document_type": "律师函"},
            headers=alice_headers,
        )
        assert hist_filtered.status_code == 200
        hf = hist_filtered.json()
        assert hf["total"] == 1
        assert hf["all_total"] == 2
        assert hf["documents"][0]["id"] == doc2_id

        # 7. 跨用户越权隔离：bob 不能查看或删除 alice 的文书
        assert (await client.get(f"/api/documents/{doc1_id}", headers=bob_headers)).status_code == 404
        assert (await client.delete(f"/api/documents/{doc1_id}", headers=bob_headers)).status_code == 404

        # 8. 本人查看详情与删除
        detail_resp = await client.get(f"/api/documents/{doc1_id}", headers=alice_headers)
        assert detail_resp.status_code == 200
        d1 = detail_resp.json()
        assert d1["query"] == "被告拖欠货款10万元逾期未付"
        assert d1["params"] == {"原告": "甲公司", "被告": "乙公司"}
        assert len(d1["references"]) == 2
        assert len(d1["references"][0]["content"]) == 300

        del_resp = await client.delete(f"/api/documents/{doc1_id}", headers=alice_headers)
        assert del_resp.status_code == 200
        assert (await client.get(f"/api/documents/{doc1_id}", headers=alice_headers)).status_code == 404

        hist_after_del = await client.get("/api/documents/history", headers=alice_headers)
        assert hist_after_del.json()["all_total"] == 1
    finally:
        documents.DocumentAgent = orig_doc_agent
        documents.get_retrieval_agent = orig_get_retriever


async def test_chat_session_management(client: AsyncClient):
    alice = await User.get(username="alice")
    alice_token = (await client.post("/api/auth/login", json={
        "username": "alice", "password": "NewPassword456"
    })).json()["access_token"]
    bob_token = (await client.post("/api/auth/login", json={
        "username": "bob", "password": "BobPassword123"
    })).json()["access_token"]
    alice_headers = {"Authorization": f"Bearer {alice_token}"}
    bob_headers = {"Authorization": f"Bearer {bob_token}"}

    s1 = await ChatSession.create(user=alice, session_id="sess-mgmt-1")
    s2 = await ChatSession.create(user=alice, session_id="sess-mgmt-2")

    # 重命名 + 置顶
    r_upd = await client.patch(
        f"/api/chat/sessions/{s1.session_id}",
        json={"title": "竞业限制咨询", "is_pinned": True},
        headers=alice_headers,
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["title"] == "竞业限制咨询"
    assert r_upd.json()["is_pinned"] is True

    # 跨用户不可越权修改
    assert (await client.patch(
        f"/api/chat/sessions/{s1.session_id}",
        json={"title": "越权修改"},
        headers=bob_headers,
    )).status_code == 404

    # 未归档会话不允许批量删除（返 400）
    r_bad_del = await client.post(
        "/api/chat/sessions/batch",
        json={"session_ids": [s1.session_id, s2.session_id], "action": "delete"},
        headers=alice_headers,
    )
    assert r_bad_del.status_code == 400

    # 批量归档（归档时自动取消置顶）
    r_arch = await client.post(
        "/api/chat/sessions/batch",
        json={"session_ids": [s1.session_id, s2.session_id], "action": "archive"},
        headers=alice_headers,
    )
    assert r_arch.status_code == 200 and r_arch.json()["affected"] == 2

    listed = (await client.get("/api/chat/sessions", headers=alice_headers)).json()["sessions"]
    by_id = {x["session_id"]: x for x in listed}
    assert by_id[s1.session_id]["is_archived"] is True
    assert by_id[s1.session_id]["is_pinned"] is False

    # 已归档会话不可置顶
    assert (await client.patch(
        f"/api/chat/sessions/{s1.session_id}",
        json={"is_pinned": True},
        headers=alice_headers,
    )).status_code == 400

    # 取消归档其中一条，另一条已归档会话可执行批量删除
    assert (await client.post(
        "/api/chat/sessions/batch",
        json={"session_ids": [s1.session_id], "action": "unarchive"},
        headers=alice_headers,
    )).status_code == 200

    r_ok_del = await client.post(
        "/api/chat/sessions/batch",
        json={"session_ids": [s2.session_id], "action": "delete"},
        headers=alice_headers,
    )
    assert r_ok_del.status_code == 200 and r_ok_del.json()["affected"] == 1
    assert await ChatSession.get_or_none(session_id=s2.session_id) is None


async def main():
    # 强制在 DEBUG=False 下启用内存黑名单钩子，验证离线钩子优先级高于 DEBUG=False 未初始化检查
    orig_debug = settings.DEBUG
    settings.DEBUG = False
    enable_memory_blacklist()
    await init_memory_db()
    try:
        app = build_test_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            await test_security_and_validation(client)
            print("[1/6] 密码安全边界、异常哈希防御与非 UUID Token 拦截 ... OK")
            await test_is_activate_flow(client)
            print("[2/6] is_activate 登录防枚举与全局鉴权 403 即时拦截 ... OK")
            await test_logout_blacklist_and_legacy_token(client)
            print("[3/6] Redis 单次退出黑名单（DEBUG=False 内存钩子）与无 jti 老 Token 兼容 ... OK")
            await test_profile_and_token_version_password_change(client)
            print("[4/6] 个人资料修改、token_version 改密全局吊销与同秒重登无误伤 ... OK")
            await test_documents_persistence_routes_and_isolation(client)
            print("[5/6] 文书落库、引用 300 字瘦身、流式落库异常隔离、UUID 防 500 与越权防护 ... OK")
            await test_chat_session_management(client)
            print("[6/6] 会话重命名、置顶、归档、批量操作与未归档禁止批量删除 ... OK")
        print("=== 用户体系与文书持久化回归测试全部通过 ===")
    finally:
        await close_memory_db()
        disable_memory_blacklist()
        settings.DEBUG = orig_debug


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    asyncio.run(main())
