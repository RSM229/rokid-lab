"""MissingGreenlet 根治回归（2026-12-15）。

线上事故：runtime/chat 路由在 `record_conversation_projection` 失败时
`await db.rollback()`，rollback 会 expire 本 session 内全部 ORM 实例
（`expire_on_commit=False` 只管 commit 管不到 rollback）。之后 run() 里
同步访问 `user.id` 触发 lazy load → `pool_pre_ping` 在同步 checkout 路径
调 aiomysql.ping → `MissingGreenlet` → 500。

修法：路由在 rollback 前物化 `user_snapshot`（id/org_role/role/
effective_permissions）传入 run；run 用纯值代理替换 user，下游
finish/context/proposals 全程不触碰 expired 的 ORM 对象。
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

_WORKDIR = tempfile.mkdtemp(prefix="gdjl_mg_")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(
    Path(_WORKDIR) / "test.db").replace("\\", "/")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from app.db import Base  # noqa: E402
from app.models.agent_session_event import AgentSessionEvent  # noqa: E402
from app.models.agent_attachment import AgentAttachment  # noqa: E402
from app.services import agent_runtime_v2  # noqa: E402


class PoisonUser:
    """模拟已完全 expired 的 user ORM 对象：任何属性访问都抛错。

    真实场景：调用方 rollback 后 user 全部属性 expired，且在进 run 前
    已物化 user_snapshot 传入；run 全程不应再读这个对象的任何属性。
    """

    def _boom(self):
        raise RuntimeError("expired user attribute accessed — MissingGreenlet")

    @property
    def id(self):
        self._boom()

    @property
    def org_role(self):
        self._boom()

    @property
    def role(self):
        self._boom()

    @property
    def effective_permissions(self):
        self._boom()

    def has_permission(self, permission):
        self._boom()


class MissingGreenletFixTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_async_engine(os.environ["DATABASE_URL"])

    def tearDown(self):
        asyncio.run(self.engine.dispose())

    def _run(self, fn):
        async def main():
            async with self.engine.begin() as conn:
                await conn.run_sync(lambda c: Base.metadata.create_all(
                    c, tables=[AgentSessionEvent.__table__, AgentAttachment.__table__]))
            async with AsyncSession(self.engine) as db:
                return await fn(db)
        return asyncio.run(main())

    def test_expired_user_with_snapshot_never_touches_orm(self):
        async def inner(db):
            calls = {"n": 0}

            async def fake_message(messages, **kwargs):
                calls["n"] += 1
                return ({
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{
                        "id": "call_final", "type": "function",
                        "function": {"name": "final",
                                     "arguments": '{"text":"已完成"}'},
                    }],
                }, SimpleNamespace(model_id="fake"))

            # 调用方在 rollback 前物化的快照（纯值）
            snapshot = {
                "id": 7,
                "org_role": None,
                "role": "supervision_engineer",
                "effective_permissions": set(),
            }
            original = agent_runtime_v2.model_gateway.chat_completion_message
            agent_runtime_v2.model_gateway.chat_completion_message = fake_message
            try:
                result = await agent_runtime_v2.run(
                    db, user=PoisonUser(), user_id=7, user_snapshot=snapshot,
                    project=None, project_id=16,
                    conversation_id="C_MG", message="收尾", attachment_ids=[],
                )
            finally:
                agent_runtime_v2.model_gateway.chat_completion_message = original
            self.assertEqual(calls["n"], 1)
            self.assertEqual(result["reply"], "已完成")

        self._run(inner)


if __name__ == "__main__":
    unittest.main()
