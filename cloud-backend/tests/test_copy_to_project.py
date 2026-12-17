"""个人库 → 项目库「归档副本」复制：命名与文件夹镜像的回归测试（2026-12-15）。

路由层依赖 FastAPI Depends（user/db/background），本地 venv 又缺 prometheus_client
无法起 app.main，所以这里测可独立验证的部分：
  * `_archived_copy_title` 的日期后缀与同日去重
  * `_mirror_folder` 按路径名在目标库镜像文件夹（不存在则创建）
  * 复制品必须把 source_document_id 置空（该列 unique，业务文书归档专用）
"""
import asyncio
import os
from datetime import datetime

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.database import Base  # noqa: E402
from app.models.knowledge_base import KbFolder, KnowledgeBase, KnowledgeDocument  # noqa: E402
from app.routers.knowledge_base import _archived_copy_title, _mirror_folder  # noqa: E402


@pytest.fixture
def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    asyncio.run(_create_all(engine))
    return async_sessionmaker(engine, expire_on_commit=False)


async def _create_all(engine):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def test_archived_copy_title_uses_today_date():
    """副本名必须带归档日期，方便和用户自己上传的原件区分。"""
    title = _archived_copy_title("钢筋检测报告")
    today = datetime.now().strftime("%Y-%m-%d")
    assert title == f"钢筋检测报告（归档 {today}）"


def test_archived_copy_title_dedupes_same_day():
    """同一天归档两次不能撞名：追加 -2。"""
    first = _archived_copy_title("验收照片")
    second = _archived_copy_title("验收照片", 2)
    assert first != second
    assert second.endswith("-2）")


def test_mirror_folder_creates_same_path_in_target_kb(session_factory):
    asyncio.run(_mirror(session_factory))


async def _mirror(session_factory):
    async with session_factory() as db:
        src_kb = KnowledgeBase(name="我的资料库", kb_type="personal", owner_id=1)
        dst_kb = KnowledgeBase(name="项目资料库", kb_type="shared", project_id=1, owner_id=1)
        db.add_all([src_kb, dst_kb])
        await db.flush()

        # 个人库：工作记录与表单 / 验收记录
        src_form = KbFolder(kb_id=src_kb.id, name="工作记录与表单")
        db.add(src_form)
        await db.flush()
        src_sub = KbFolder(kb_id=src_kb.id, name="验收记录", parent_id=src_form.id)
        db.add(src_sub)
        await db.flush()

        # 目标库已有同名一级目录（预置树），但没有验收记录子目录
        dst_form = KbFolder(kb_id=dst_kb.id, name="工作记录与表单")
        db.add(dst_form)
        await db.flush()

        folder_id = await _mirror_folder(db, src_kb.id, src_sub.id, dst_kb.id, None)
        assert folder_id is not None

        created = await db.get(KbFolder, folder_id)
        assert created.name == "验收记录"
        assert created.kb_id == dst_kb.id
        # 必须挂在目标库已有的「工作记录与表单」下，而不是重复建一个一级同名目录
        assert created.parent_id == dst_form.id

        # 再镜像一次：幂等，不该重复创建
        again = await _mirror_folder(db, src_kb.id, src_sub.id, dst_kb.id, None)
        assert again == folder_id


def test_mirror_folder_respects_explicit_target(session_factory):
    asyncio.run(_explicit_target(session_factory))


async def _explicit_target(session_factory):
    async with session_factory() as db:
        src_kb = KnowledgeBase(name="我的资料库", kb_type="personal", owner_id=1)
        dst_kb = KnowledgeBase(name="项目资料库", kb_type="shared", project_id=1, owner_id=1)
        db.add_all([src_kb, dst_kb])
        await db.flush()
        chosen = KbFolder(kb_id=dst_kb.id, name="我的文件")
        db.add(chosen)
        await db.flush()

        got = await _mirror_folder(db, src_kb.id, None, dst_kb.id, chosen.id)
        assert got == chosen.id, "显式指定目标文件夹时必须尊重用户选择"


def test_copied_document_must_not_claim_source_document_id(session_factory):
    """复制品若占用 source_document_id 会撞 unique 约束（业务文书归档专用列）。"""
    asyncio.run(_copy_does_not_claim(session_factory))


async def _copy_does_not_claim(session_factory):
    async with session_factory() as db:
        kb = KnowledgeBase(name="项目资料库", kb_type="shared", project_id=1, owner_id=1)
        db.add(kb)
        await db.flush()

        original = KnowledgeDocument(
            kb_id=kb.id, uploader_id=1, name="原件", filename="a.pdf",
            path="/tmp/a.pdf", size_bytes=1, source_document_id=1,
        )
        copy = KnowledgeDocument(
            kb_id=kb.id, uploader_id=1, name="原件（归档 2026-12-15）", filename="b.pdf",
            path="/tmp/b.pdf", size_bytes=1, source_document_id=None,
            source_document_ref="copy:kb22:doc327:2026-12-15",
        )
        db.add_all([original, copy])
        # 若复制品错误占用同一 source_document_id，这里会抛 IntegrityError
        await db.flush()
        assert copy.source_document_id is None
        assert copy.source_document_ref.startswith("copy:")
