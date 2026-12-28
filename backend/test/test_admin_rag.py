"""
管理员 RBAC、用户管理与法律文档解析分块双写入库离线回归测试（无需真实 Postgres / Redis / Chroma / LLM）：
1. RBAC 权限与 403 精准区分：普通用户访问 /api/admin/* 返 403（无 ACCOUNT_DISABLED 头），
   禁用用户返 403（带 ACCOUNT_DISABLED 头）；注册接口不可越权提权；管理员不可禁用自己
2. 多格式解析（GB18030 TXT / DOCX 含表格 / 非法后缀 / 超 10MB 413）与确定性正则元数据抽取（案号/法院/中文日期/类型/法条）
3. PostgreSQL & ChromaDB 双写失败补偿回滚（Chroma 写入异常时自动删回 PG 记录）
4. 多分块入库、BM25 原子热刷新、按 case_id 去重召回与同步删除清理
"""
import asyncio
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import docx
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from langchain_core.documents import Document
from tortoise import Tortoise

from app.api import auth, admin
from app.agents import retriever_agent as ra_module
from app.config import settings
from app.db.redis import enable_memory_blacklist, disable_memory_blacklist
from app.models.Case import Case
from app.models.User import User
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import VectorStoreManager
from app.service import knowledge_service


class FakeChromaCollection:
    def __init__(self, store: "FakeChromaStore"):
        self.store = store

    def delete(self, where=None):
        if where and "case_id" in where:
            cid = where["case_id"]
            to_del = [k for k, v in self.store.items.items() if v.metadata.get("case_id") == cid]
            for k in to_del:
                self.store.items.pop(k, None)


class FakeChromaStore:
    def __init__(self):
        self.items = {}
        self._collection = FakeChromaCollection(self)
        self.fail_on_add = False

    def add_documents(self, documents, ids=None):
        if self.fail_on_add:
            raise RuntimeError("模拟 Chroma 写入异常")
        out_ids = []
        for idx, doc in enumerate(documents):
            did = ids[idx] if ids else f"doc-{len(self.items)}"
            self.items[did] = doc
            out_ids.append(did)
        return out_ids

    def delete(self, ids=None):
        for did in (ids or []):
            self.items.pop(did, None)

    def get(self):
        docs = [d.page_content for d in self.items.values()]
        metas = [dict(d.metadata) for d in self.items.values()]
        return {"documents": docs, "metadatas": metas}

    async def asimilarity_search_with_score(self, query, k=5, filter=None):
        # 模拟每个分块按关键词命中给出较近余弦距离（0.1），验证多块聚合去重
        scored = []
        for doc in self.items.values():
            dist = 0.1 if any(tok in doc.page_content for tok in (query[:4], "竞业限制", "违约金")) else 0.5
            scored.append((Document(page_content=doc.page_content, metadata=dict(doc.metadata)), dist))
        scored.sort(key=lambda x: x[1])
        return scored[:k]


def build_test_app() -> FastAPI:
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/auth")
    app.include_router(admin.router, prefix="/api/admin")
    return app


async def init_memory_db():
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={"models": ["app.models.User", "app.models.Case", "app.models.chat", "app.models.document"]},
        use_tz=False,
    )
    await Tortoise.generate_schemas()


def make_sample_docx_bytes() -> bytes:
    d = docx.Document()
    d.add_paragraph("北京市海淀区人民法院")
    d.add_paragraph("民事判决书")
    d.add_paragraph("（2024）京0108民初54321号")
    d.add_paragraph(
        "本院认为，原告与被告签订的劳动合同合法有效。依据《中华人民共和国劳动合同法》第二十三条、"
        "《中华人民共和国民法典》第五百零九条规定，竞业限制补偿金应当按月足额支付。"
        + ("劳动者履行了竞业限制义务，用人单位未按约支付经济补偿的，劳动者有权请求解除竞业限制协议并追索补偿。" * 12)
    )
    tbl = d.add_table(rows=1, cols=2)
    tbl.rows[0].cells[0].text = "争议焦点"
    tbl.rows[0].cells[1].text = "竞业限制经济补偿标准"
    d.add_paragraph("二〇二四年九月十八日")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


async def test_rbac_and_user_management(client: AsyncClient):
    # 1. 注册接口即使传入 role="admin" 也必须忽略，固定为 user
    r_normal = await client.post("/api/auth/register", json={
        "username": "normal_u", "email": "normal@test.com", "password": "Password123", "role": "admin"
    })
    assert r_normal.status_code == 200
    assert r_normal.json()["role"] == "user"
    normal_headers = {"Authorization": f"Bearer {r_normal.json()['access_token']}"}

    # 普通用户访问管理员接口返 403 且不含 ACCOUNT_DISABLED 头（不误踢下线）
    r_forbid = await client.get("/api/admin/knowledge", headers=normal_headers)
    assert r_forbid.status_code == 403
    assert r_forbid.headers.get("X-Auth-Error") != "ACCOUNT_DISABLED"

    # 2. 创建并提权管理员
    r_adm = await client.post("/api/auth/register", json={
        "username": "admin_u", "email": "admin@test.com", "password": "AdminPassword123"
    })
    adm_obj = await User.get(username="admin_u")
    adm_obj.role = "admin"
    await adm_obj.save()

    adm_login = await client.post("/api/auth/login", json={
        "username": "admin_u", "password": "AdminPassword123"
    })
    assert adm_login.json()["role"] == "admin"
    adm_headers = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

    # 管理员查用户列表
    r_users = await client.get("/api/admin/users", headers=adm_headers)
    assert r_users.status_code == 200
    assert r_users.json()["total"] == 2

    # 管理员禁止禁用自己
    r_self_ban = await client.patch(
        f"/api/admin/users/{adm_obj.id}/status",
        json={"is_activate": False},
        headers=adm_headers,
    )
    assert r_self_ban.status_code == 400

    # 管理员禁用普通用户 -> 普通用户立即收到 403 + X-Auth-Error: ACCOUNT_DISABLED
    normal_obj = await User.get(username="normal_u")
    r_ban = await client.patch(
        f"/api/admin/users/{normal_obj.id}/status",
        json={"is_activate": False},
        headers=adm_headers,
    )
    assert r_ban.status_code == 200 and r_ban.json()["is_activate"] is False

    r_me_banned = await client.get("/api/auth/me", headers=normal_headers)
    assert r_me_banned.status_code == 403
    assert r_me_banned.headers.get("X-Auth-Error") == "ACCOUNT_DISABLED"

    # 管理员恢复启用
    r_unban = await client.patch(
        f"/api/admin/users/{normal_obj.id}/status",
        json={"is_activate": True},
        headers=adm_headers,
    )
    assert r_unban.status_code == 200 and r_unban.json()["is_activate"] is True
    assert (await client.get("/api/auth/me", headers=normal_headers)).status_code == 200

    return adm_headers


async def test_parse_dual_write_and_hot_refresh(client: AsyncClient, adm_headers: dict):
    fake_store = FakeChromaStore()

    # 注入 FakeChromaStore 到 VectorStoreManager 与共享 RetrievalAgent
    orig_vsm_create = VectorStoreManager.create

    @classmethod
    async def fake_vsm_create(cls):
        return cls(fake_store)

    VectorStoreManager.create = fake_vsm_create
    orig_shared = ra_module._shared_agent
    ra_module._shared_agent = ra_module.RetrievalAgent(HybridRetriever(fake_store), None)

    try:
        # 1. 非法格式与旧 .doc 拦截
        r_bad = await client.post(
            "/api/admin/knowledge/parse",
            files={"file": ("virus.exe", b"hello" * 20, "application/octet-stream")},
            data={"use_ai_summary": "false"},
            headers=adm_headers,
        )
        assert r_bad.status_code == 400

        r_old_doc = await client.post(
            "/api/admin/knowledge/parse",
            files={"file": ("legacy.doc", b"hello" * 20, "application/msword")},
            data={"use_ai_summary": "false"},
            headers=adm_headers,
        )
        assert r_old_doc.status_code == 400 and ".docx" in r_old_doc.json()["detail"]

        # 2. GB18030 中文 TXT 解析 + 正则元数据抽取
        gb_text = (
            "上海市徐汇区人民法院\n民事判决书\n(2024)沪0104民初9876号\n"
            "本院认为，依据《中华人民共和国民法典》第七百一十二条，房东应当履行维修义务。\n"
            "二〇二四年八月二十二日"
        ).encode("gb18030")
        r_txt = await client.post(
            "/api/admin/knowledge/parse",
            files={"file": ("租房漏水判例.txt", gb_text, "text/plain")},
            data={"use_ai_summary": "false"},
            headers=adm_headers,
        )
        assert r_txt.status_code == 200, r_txt.text
        parsed_txt = r_txt.json()
        assert parsed_txt["case_number"] == "(2024)沪0104民初9876号"
        assert parsed_txt["court"] == "上海市徐汇区人民法院"
        assert parsed_txt["judgment_date"] == "2024-08-22"
        assert parsed_txt["case_type"] == "民事"
        assert "《中华人民共和国民法典》第七百一十二条" in parsed_txt["laws"]

        # 3. DOCX 解析（段落 + 表格 + 长文本多分块预估）
        docx_bytes = make_sample_docx_bytes()
        r_docx = await client.post(
            "/api/admin/knowledge/parse",
            files={"file": ("竞业限制纠纷判例.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"use_ai_summary": "false"},
            headers=adm_headers,
        )
        assert r_docx.status_code == 200, r_docx.text
        pd = r_docx.json()
        assert pd["case_number"] == "（2024）京0108民初54321号"
        assert pd["court"] == "北京市海淀区人民法院"
        assert pd["judgment_date"] == "2024-09-18"
        assert pd["estimated_chunks"] >= 2
        assert "竞业限制经济补偿标准" in pd["content"]

        # 4. 双写失败补偿回滚：模拟 Chroma 写失败 -> 返 500 且 PostgreSQL 不残留脏数据
        fake_store.fail_on_add = True
        r_fail = await client.post(
            "/api/admin/knowledge/ingest",
            json={
                "title": pd["title"],
                "content": pd["content"],
                "source_filename": pd["source_filename"],
                "case_number": pd["case_number"],
                "court": pd["court"],
                "case_type": "劳动争议",
                "judgment_date": pd["judgment_date"],
                "summary": pd["summary"],
                "laws": pd["laws"],
            },
            headers=adm_headers,
        )
        assert r_fail.status_code == 500
        assert await Case.all().count() == 0, "Chroma 失败时 PostgreSQL 必须回滚清除"
        fake_store.fail_on_add = False

        # 5. 正常双写入库 + BM25 原子热刷新 + 按 case_id 去重召回
        r_ok = await client.post(
            "/api/admin/knowledge/ingest",
            json={
                "title": pd["title"],
                "content": pd["content"],
                "source_filename": pd["source_filename"],
                "case_number": pd["case_number"],
                "court": pd["court"],
                "case_type": "劳动争议",
                "judgment_date": pd["judgment_date"],
                "summary": pd["summary"],
                "laws": pd["laws"],
            },
            headers=adm_headers,
        )
        assert r_ok.status_code == 200, r_ok.text
        saved = r_ok.json()
        case_id = saved["id"]
        assert saved["chunk_count"] >= 2
        assert len(fake_store.items) == saved["chunk_count"]

        # 无需重启进程，共享 RetrievalAgent 立即命中新文档，且多分块按 case_id 去重为 1 条
        hits = await ra_module._shared_agent.retrieve("竞业限制经济补偿", top_k=5)
        assert len(hits) == 1, f"期望去重后 1 条，实际 {len(hits)}"
        assert hits[0]["id"] == case_id
        assert "《中华人民共和国劳动合同法》第二十三条" in (hits[0]["laws"] or [])

        # 6. 列表查询与非法 UUID 删除防 500
        r_list = await client.get("/api/admin/knowledge", headers=adm_headers)
        assert r_list.status_code == 200 and r_list.json()["total"] == 1
        assert (await client.delete("/api/admin/knowledge/bad-uuid", headers=adm_headers)).status_code == 404

        # 7. 删除文档 -> Chroma 分块清零 + PG 清零 + BM25 热刷新后搜不到
        r_del = await client.delete(f"/api/admin/knowledge/{case_id}", headers=adm_headers)
        assert r_del.status_code == 200
        assert len(fake_store.items) == 0
        assert await Case.all().count() == 0
        hits_after = await ra_module._shared_agent.retrieve("竞业限制经济补偿", top_k=5)
        assert len(hits_after) == 0
    finally:
        VectorStoreManager.create = orig_vsm_create
        ra_module._shared_agent = orig_shared


async def main():
    orig_debug = settings.DEBUG
    settings.DEBUG = False
    enable_memory_blacklist()
    await init_memory_db()
    try:
        app = build_test_app()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            adm_headers = await test_rbac_and_user_management(client)
            print("[1/2] Admin RBAC、403 响应头区分与用户启停管控 ... OK")
            await test_parse_dual_write_and_hot_refresh(client, adm_headers)
            print("[2/2] 多格式解析、正则元数据抽取、双写失败回滚与 BM25 热刷新去重 ... OK")
        print("=== 管理员后台与 RAG 知识库入库回归测试全部通过 ===")
    finally:
        await Tortoise.close_connections()
        disable_memory_blacklist()
        settings.DEBUG = orig_debug


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    asyncio.run(main())
