"""双空间签认/归档交互修复的回归测试（2026-12-15）。

不依赖 app.main（本机 venv 缺 prometheus_client），沿用 test_signoff_chain_service
的 in-memory sqlite 写法。
"""
import asyncio
import os

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.database import Base  # noqa: E402
from app.models.document import Document  # noqa: E402
from app.models.knowledge_base import KnowledgeBase, KnowledgeDocument  # noqa: E402
from app.models.project_member import ProjectMember  # noqa: E402
from app.models.user import User  # noqa: E402
from app.routers.document import _pending_doc_badge  # noqa: E402
from app.services import project_archive  # noqa: E402
from app.services.document_signoffs import my_signoff_state  # noqa: E402


@pytest.fixture
def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    asyncio.run(_create_all(engine))
    return async_sessionmaker(engine, expire_on_commit=False)


async def _create_all(engine):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


class _Actor:
    """个人库落点只需要 actor.id。"""

    def __init__(self, user_id: int = 1):
        self.id = user_id


# ---------------------------------------------------------------------------
# D3：徽标不得把「签认走完」谎报成「已归档」，也不得把别人的签认位说成「我的」
# ---------------------------------------------------------------------------

def _my_state(**overrides):
    base = {
        "can_sign": False,
        "signable_slots": [],
        "next_slot": None,
        "is_next_for_me": False,
        "can_decide_archive": True,
        "primary_action": "archive",
        "reason": None,
        "blocked_slots": [],
    }
    base.update(overrides)
    return base


def test_badge_after_chain_complete_says_pending_decision():
    """签齐后文书仍在个人空间，徽标必须提示「待决定去向」。"""
    doc = Document(
        doc_type="旁站记录",
        title="旁站",
        content={},
        project_id=1,
        creator_id=1,
        signoff_initiator_id=1,
    )
    assert _pending_doc_badge(doc, _my_state()) == "已签齐 · 待决定去向"


def test_badge_without_chain_says_pending_decision():
    """无签认链的文书一生成就没有待签节点，也不能显示「已归档」。"""
    doc = Document(
        doc_type="监理日记",
        title="日记",
        content={},
        project_id=1,
        creator_id=1,
        signoff_initiator_id=1,
    )
    assert _pending_doc_badge(doc, _my_state()) == "待决定去向"


def test_badge_says_pending_me_only_when_i_can_sign():
    """我能签 → 待我签认。"""
    doc = Document(
        doc_type="巡视记录", title="巡视", content={}, project_id=1,
        creator_id=1, signoff_initiator_id=1,
    )
    my = _my_state(
        can_sign=True, is_next_for_me=True,
        next_slot={"key": "inspector", "label": "检查/记录人"},
        primary_action="sign",
    )
    assert _pending_doc_badge(doc, my) == "待我签认"


def test_badge_names_the_slot_when_i_cannot_sign():
    """验收记录由专监签、监理员无权时，徽标必须写「待验收人签认」而不是「待我签认」。"""
    doc = Document(
        doc_type="验收记录", title="验收", content={}, project_id=1,
        creator_id=1, signoff_initiator_id=1,
    )
    my = _my_state(
        can_sign=False,
        next_slot={"key": "acceptor", "label": "验收人"},
        primary_action="request_sign",
        reason="当前项目岗位无权签认该类记录",
    )
    assert _pending_doc_badge(doc, my) == "待验收人签认"


def test_badge_still_guides_next_signer():
    """有待签节点时保持原有引导文案（不被本次改动带坏）。"""
    doc = Document(
        doc_type="监理工程师通知单（质量类）",
        title="通知单",
        content={},
        project_id=1,
        creator_id=1,
        signoff_initiator_id=1,
    )
    assert _pending_doc_badge(doc, _my_state(next_slot={"key": "chief", "label": "总监理工程师或代表"})) == "待总监签认"


# ---------------------------------------------------------------------------
# D1：出口 A 落个人库时把状态写成 personal（区分「用户已选择」）
# ---------------------------------------------------------------------------

def test_save_to_personal_marks_status_personal(session_factory, tmp_path, monkeypatch):
    asyncio.run(_save_to_personal(session_factory, tmp_path, monkeypatch))


async def _save_to_personal(session_factory, tmp_path, monkeypatch):
    source = tmp_path / "doc.docx"
    source.write_bytes(b"docx-bytes")

    async def fake_ensure_file(db, doc):
        return source

    monkeypatch.setattr(project_archive, "_ensure_document_file", fake_ensure_file)
    monkeypatch.setattr(project_archive, "_kb_root", lambda: tmp_path / "user_kb")

    async with session_factory() as db:
        doc = Document(
            doc_type="旁站记录",
            title="旁站记录",
            content={},
            project_id=1,
            creator_id=7,
            form_code="gd_b_217_pangzhan",
            archive_sync_status="awaiting_signoff",
            signoff_initiator_id=7,
        )
        db.add(doc)
        await db.flush()

        archived = await project_archive.sync_document_to_project_archive(
            db, doc, _Actor(7), force=True, target="personal"
        )
        await db.commit()

        assert archived is not None
        # 破坏验证：修复前这里恒为 "synced"，导致用户「仅自己可见」的选择无处记录。
        assert doc.archive_sync_status == "personal"
        assert doc.archive_kb_document_id == archived.id
        kb = await db.get(KnowledgeBase, archived.kb_id)
        assert kb.kb_type == "personal"


# ---------------------------------------------------------------------------
# D2：回填不得搬走用户已选择「存个人」的文书（仍迁移历史文书）
# ---------------------------------------------------------------------------

def test_backfill_skips_personal_but_keeps_legacy(session_factory, tmp_path, monkeypatch):
    asyncio.run(_backfill_skips(session_factory, tmp_path, monkeypatch))


async def _backfill_skips(session_factory, tmp_path, monkeypatch):
    source = tmp_path / "legacy.docx"
    source.write_bytes(b"docx-bytes")
    monkeypatch.setattr(project_archive, "_kb_root", lambda: tmp_path / "user_kb")

    async with session_factory() as db:
        kb = KnowledgeBase(name="我的资料库", kb_type="personal", owner_id=1)
        db.add(kb)
        await db.flush()

        # 用户已选择存个人：状态 personal
        chosen = Document(
            doc_type="旁站记录", title="个人留存", content={}, project_id=1,
            creator_id=1, docx_path=str(source), form_code="gd_b_217_pangzhan",
            archive_sync_status="personal", signoff_initiator_id=1,
        )
        # 历史文书：旧代码写 synced、落在个人库，必须仍被回填迁移
        legacy = Document(
            doc_type="旁站记录", title="历史文书", content={}, project_id=1,
            creator_id=1, docx_path=str(source), form_code="gd_b_217_pangzhan",
            archive_sync_status="synced", signoff_initiator_id=None,
        )
        db.add_all([chosen, legacy])
        await db.flush()

        chosen_row = KnowledgeDocument(
            kb_id=kb.id, uploader_id=1, folder_id=None, name="个人留存",
            filename="a.docx", path=str(source), source_document_id=chosen.id,
        )
        legacy_row = KnowledgeDocument(
            kb_id=kb.id, uploader_id=1, folder_id=None, name="历史文书",
            filename="b.docx", path=str(source), source_document_id=legacy.id,
        )
        db.add_all([chosen_row, legacy_row])
        await db.flush()
        chosen.archive_kb_document_id = chosen_row.id
        chosen.archive_synced_revision = chosen.content_revision or 1
        legacy.archive_kb_document_id = legacy_row.id
        legacy.archive_synced_revision = legacy.content_revision or 1
        await db.flush()

        candidates = await project_archive.list_archive_candidates(db, 1)
        ids = {doc.id for doc in candidates}

        assert chosen.id not in ids, "已选择存个人的文书不应被回填迁移"
        assert legacy.id in ids, "历史个人库文书仍需迁移，不能一并跳过"


# ---------------------------------------------------------------------------
# 权限硬门槛 + 顺序软引导：my_signoff_state 决定前端按钮
# ---------------------------------------------------------------------------

def _user(user_id: int, role: str) -> User:
    return User(id=user_id, username=f"u{user_id}", password_hash="x",
                real_name=f"u{user_id}", role=role)


async def _seed(db, *, doc_type: str, form_code: str | None, creator_id: int):
    doc = Document(
        doc_type=doc_type, title=doc_type, content={}, project_id=1,
        creator_id=creator_id, form_code=form_code,
        archive_sync_status="awaiting_signoff", signoff_initiator_id=creator_id,
    )
    db.add(doc)
    for uid, role in ((1, "inspector"), (2, "special_supervisor"), (3, "chief_supervisor")):
        db.add(ProjectMember(project_id=1, user_id=uid, role=role))
    await db.flush()
    return doc


def test_inspector_cannot_sign_acceptance_and_gets_request_sign(session_factory):
    """监理员面对验收记录：不能签、应给出「送签」而不是「前往签名」，且原因可展示。"""
    asyncio.run(_inspector_acceptance(session_factory))


async def _inspector_acceptance(session_factory):
    async with session_factory() as db:
        doc = await _seed(db, doc_type="验收记录", form_code=None, creator_id=1)
        state = await my_signoff_state(db, doc, _user(1, "inspector"))

        assert state["can_sign"] is False
        assert state["primary_action"] == "request_sign"
        assert state["next_slot"]["key"] == "acceptor"
        assert state["is_next_for_me"] is False
        assert state["reason"] == "当前项目岗位无权签认该类记录"
        assert state["can_decide_archive"] is True


def test_special_supervisor_can_sign_acceptance(session_factory):
    """专监面对同一份验收记录：可以签，主按钮应为「去签认」。"""
    asyncio.run(_supervisor_acceptance(session_factory))


async def _supervisor_acceptance(session_factory):
    async with session_factory() as db:
        doc = await _seed(db, doc_type="验收记录", form_code=None, creator_id=2)
        state = await my_signoff_state(db, doc, _user(2, "special_supervisor"))

        assert state["can_sign"] is True
        assert state["primary_action"] == "sign"
        assert state["is_next_for_me"] is True
        assert [s["key"] for s in state["signable_slots"]] == ["acceptor"]
        assert state["reason"] is None


def test_non_creator_without_permission_is_readonly(session_factory):
    """既不能签、又不是创建人：拿不到归档出口。"""
    asyncio.run(_readonly_case(session_factory))


async def _readonly_case(session_factory):
    async with session_factory() as db:
        doc = await _seed(db, doc_type="验收记录", form_code=None, creator_id=3)
        state = await my_signoff_state(db, doc, _user(1, "inspector"))

        assert state["can_sign"] is False
        assert state["can_decide_archive"] is False
