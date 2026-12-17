"""签认链服务层测试：DB 交互不依赖 app.main（避开 prometheus_client 依赖）。"""
import asyncio
import os

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.database import Base  # noqa: E402
from app.models.document import Document  # noqa: E402
from app.models.document_signoff import DocumentSignoff  # noqa: E402
from app.services.document_signoffs import (  # noqa: E402
    chain_complete,
    next_pending_node,
    signoff_chain_nodes,
)


@pytest.fixture
def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    asyncio.run(_create_all(engine))
    return async_sessionmaker(engine, expire_on_commit=False)


async def _create_all(engine):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def test_chain_progresses_across_signatures(session_factory):
    asyncio.run(_chain_progresses(session_factory))


async def _chain_progresses(session_factory):
    """通知单：专监/总监任选 → 盖章；两次签认后链才完成。"""
    async with session_factory() as db:
        doc = Document(
            doc_type="监理工程师通知单（质量类）",
            title="通知单",
            content={},
            project_id=1,
            creator_id=1,
            form_code="gd_b_215_tongzhi",
            signoff_initiator_id=1,
        )
        db.add(doc)
        await db.flush()

        # 初始：待专监/总监
        assert await next_pending_node(db, doc) == ["supervisor", "chief"]
        assert not await chain_complete(db, doc)

        # 专监签认
        db.add(DocumentSignoff(
            document_id=doc.id, revision=1, slot="supervisor",
            signer_id=2, signer_name="专监", signature_id=1,
            signature_hash="h", content_hash="c", signed_pdf_path="",
        ))
        await db.flush()
        assert await next_pending_node(db, doc) == ["project_seal"]
        assert not await chain_complete(db, doc)

        # 项目章
        db.add(DocumentSignoff(
            document_id=doc.id, revision=1, slot="project_seal",
            signer_id=3, signer_name="总监", signature_id=2,
            signature_hash="h2", content_hash="c", signed_pdf_path="",
        ))
        await db.flush()
        assert await chain_complete(db, doc)


def test_single_slot_chain_completes_after_one_signature(session_factory):
    asyncio.run(_single_slot(session_factory))


async def _single_slot(session_factory):
    """旁站记录：本人签一次即完成。"""
    async with session_factory() as db:
        doc = Document(
            doc_type="旁站记录", title="旁站", content={},
            project_id=1, creator_id=1, signoff_initiator_id=1,
        )
        db.add(doc)
        await db.flush()
        assert signoff_chain_nodes(doc) == [["inspector"]]
        assert not await chain_complete(db, doc)
        db.add(DocumentSignoff(
            document_id=doc.id, revision=1, slot="inspector",
            signer_id=1, signer_name="监理员", signature_id=1,
            signature_hash="h", content_hash="c", signed_pdf_path="",
        ))
        await db.flush()
        assert await chain_complete(db, doc)
