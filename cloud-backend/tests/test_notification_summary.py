"""Tab 红点（待办口径）的回归测试（2026-12-15）。

口径：红点 = **点进去看得见的待处理事项**，不是未读通知数。
  * todo = 协作待办 pending + 任务待办 pending
  * work = 我创建的「已驳回」记录（已审批不算，用户明确不要）
  * kb   = 我创建的 awaiting_signoff 待归档文书
  * mine = 0（「我」页没有待处理语义，不挂红点）

历史教训：用未读通知做红点会出现「工作记录红点 34，点进去是空的」——
因为那 34 条是 12-04 的 approved/rejected 通知，而工作记录页默认只看今天。
"""
import asyncio
import os
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.database import Base  # noqa: E402
from app.models.document import Document  # noqa: E402
from app.models.notification import Notification  # noqa: E402
from app.models.user import User  # noqa: E402
from app.models.work_record import WorkRecord  # noqa: E402
from app.services import notification as notif  # noqa: E402


@pytest.fixture
def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    asyncio.run(_create_all(engine))
    return async_sessionmaker(engine, expire_on_commit=False)


async def _create_all(engine):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _reset():
    notif._summary_cache.clear()


def _user(user_id: int, project_id: int | None = 1) -> User:
    return User(
        id=user_id, username=f"u{user_id}", password_hash="x",
        real_name=f"u{user_id}", role="inspector", project_id=project_id,
    )


def test_rejected_counts_but_approved_does_not(session_factory):
    """已驳回 = 要你改，算红点；已审批已通过 = 处理完了，不算。"""
    asyncio.run(_rejected_only(session_factory))


async def _rejected_only(session_factory):
    _reset()
    async with session_factory() as db:
        db.add(_user(21))
        db.add_all([
            WorkRecord(project_id=1, creator_id=21, record_type="巡视",
                       record_date=date(2026, 12, 15), status="已驳回"),
            WorkRecord(project_id=1, creator_id=21, record_type="巡视",
                       record_date=date(2026, 12, 15), status="已驳回"),
            WorkRecord(project_id=1, creator_id=21, record_type="巡视",
                       record_date=date(2026, 12, 4), status="已审批"),
            WorkRecord(project_id=1, creator_id=22, record_type="巡视",
                       record_date=date(2026, 12, 15), status="已驳回"),  # 别人的
        ])
        await db.commit()
        summary = await notif.unread_summary(21, db)

    assert summary["by_tab"].get("work") == 2, "只算自己的已驳回；已审批与别人的都不算"


def test_awaiting_signoff_counts_as_kb(session_factory):
    """待归档文书算资料库红点，与个人空间「待归档」区一致。"""
    asyncio.run(_kb_counts(session_factory))


async def _kb_counts(session_factory):
    _reset()
    async with session_factory() as db:
        db.add(_user(23))
        db.add_all([
            Document(project_id=1, creator_id=23, doc_type="验收记录", title="a",
                     content={}, archive_sync_status="awaiting_signoff"),
            Document(project_id=1, creator_id=23, doc_type="验收记录", title="b",
                     content={}, archive_sync_status="awaiting_signoff"),
            Document(project_id=1, creator_id=23, doc_type="验收记录", title="c",
                     content={}, archive_sync_status="synced"),  # 已归档，不算
        ])
        await db.commit()
        summary = await notif.unread_summary(23, db)

    assert summary["by_tab"].get("kb") == 2


def test_unread_notifications_do_not_become_badges(session_factory):
    """核心回归：未读通知不再产生 tab 红点（避免"红点 34 但页面空"）。"""
    asyncio.run(_notifications_not_badges(session_factory))


async def _notifications_not_badges(session_factory):
    _reset()
    async with session_factory() as db:
        db.add(_user(25))
        # 模拟线上那 87 条：全是历史 approved/rejected 通知（时间在近 7 天内）
        recent = datetime.now().timestamp()
        db.add_all([
            Notification(user_id=25, title="approved", body="",
                         event_type="work_record_approved", is_read=False, ts=recent - 30),
            Notification(user_id=25, title="rejected", body="",
                         event_type="work_record_rejected", is_read=False, ts=recent - 20),
            Notification(user_id=25, title="generic", body="",
                         event_type="notification", is_read=False, ts=recent - 10),
        ])
        await db.commit()
        summary = await notif.unread_summary(25, db)

    assert summary["by_tab"] == {}, "没有待处理事项时不应有 tab 红点"
    assert summary["unread"] == 0
    # 但「消息」入口仍能看到这些未读
    assert summary["recent_unread"] == 3, "近 7 天未读仍要统计给消息入口"


def test_old_notifications_excluded_from_recent_unread(session_factory):
    """超过 7 天的未读不计入 recent_unread（避免历史积压变成永久红点）。"""
    asyncio.run(_old_excluded(session_factory))


async def _old_excluded(session_factory):
    _reset()
    async with session_factory() as db:
        db.add(_user(27))
        db.add_all([
            Notification(user_id=27, title="old", body="",
                         event_type="notification", is_read=False, ts=1.0),  # 1970 年，远超 7 天
        ])
        await db.commit()
        summary = await notif.unread_summary(27, db)

    assert summary["recent_unread"] == 0


def test_mine_tab_never_has_badge(session_factory):
    """「我」页没有待处理语义，永远不挂红点（用户曾困惑找不到红点在哪）。"""
    asyncio.run(_mine_never(session_factory))


async def _mine_never(session_factory):
    _reset()
    async with session_factory() as db:
        db.add(_user(29))
        db.add(Notification(user_id=29, title="无内容", body="",
                            event_type="notification", is_read=False, ts=2.0))
        await db.commit()
        summary = await notif.unread_summary(29, db)

    assert "mine" not in summary["by_tab"]


def test_work_ranges_group_rejected_by_date(session_factory):
    """待处理记录要能按时间范围分组：今天/本周/本月/全部。

    用户的要求：红点长在能看见它的筛选上（本周的红点标在本周），不要弹说明。
    """
    asyncio.run(_work_ranges(session_factory))


async def _work_ranges(session_factory):
    _reset()
    today = date.today()
    async with session_factory() as db:
        db.add(_user(31))
        db.add_all([
            WorkRecord(project_id=1, creator_id=31, record_type="巡视",
                       record_date=today, status="已驳回"),
            # 8 天前：不在本周，可能在本月（月边界由当月天数决定）
            WorkRecord(project_id=1, creator_id=31, record_type="巡视",
                       record_date=today - timedelta(days=8), status="已驳回"),
            # 60 天前：只算「全部」
            WorkRecord(project_id=1, creator_id=31, record_type="巡视",
                       record_date=today - timedelta(days=60), status="已驳回"),
            WorkRecord(project_id=1, creator_id=31, record_type="巡视",
                       record_date=today, status="已审批"),  # 已审批不算
        ])
        await db.commit()
        summary = await notif.unread_summary(31, db)

    ranges = summary["work_ranges"]
    assert ranges["today"] == 1
    assert ranges["all"] == 3, "全部含三条已驳回；已审批不计"
    assert ranges["today"] <= ranges["week"] <= ranges["month"] <= ranges["all"], \
        "范围应递减：今天 ⊆ 本周 ⊆ 本月 ⊆ 全部"


def test_summary_swallows_errors(monkeypatch):
    """汇总异常时返回全 0，红点坏了不能连累页面。"""
    _reset()

    async def boom(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(notif, "async_session", boom, raising=False)
    result = asyncio.run(notif.unread_summary(99))
    assert result["unread"] == 0
    assert result["by_tab"] == {}
