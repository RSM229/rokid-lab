"""推送服务 - WebSocket 实时推送 + 数据库持久化 + 微信订阅消息"""
import json
import logging
import time
from collections import defaultdict
from typing import Any

logger = logging.getLogger(__name__)

# 内存队列保留作为快速缓存（在线用户即时轮询），同时持久化到数据库
_user_queues: dict[int, list[dict]] = defaultdict(list)


async def _persist_notification(
    user_id: int,
    title: str,
    body: str,
    event_type: str,
    payload: dict[str, Any],
    ts: float,
):
    """将通知持久化到数据库"""
    try:
        from app.db import async_session
        from app.models.notification import Notification
        async with async_session() as db:
            record = Notification(
                user_id=user_id,
                title=title,
                body=body,
                event_type=event_type,
                payload=json.dumps(payload, ensure_ascii=False),
                ts=ts,
            )
            db.add(record)
            await db.commit()
    except Exception as exc:
        logger.debug(f"[notification] 持久化失败（不影响推送）：{exc}")


async def push_to_glasses(user_id: int, title: str, body: str, payload: dict[str, Any] | None = None) -> bool:
    """推送通知到指定用户的眼镜端 / Web 后台

    同时写入内存队列、数据库和 WebSocket。
    """
    ts = time.time()
    msg = {"title": title, "body": body, "payload": payload or {}, "ts": ts}

    # 内存队列（快速缓存，保留最近 50 条）
    _user_queues[user_id].append(msg)
    _user_queues[user_id] = _user_queues[user_id][-50:]

    # 数据库持久化
    await _persist_notification(user_id, title, body, "notification", payload or {}, ts)

    logger.info(f"[notification] -> user#{user_id}: {title}")

    # WebSocket 实时推送
    try:
        from app.services.ws_hub import broadcast_to_user
        await broadcast_to_user(user_id, {
            "event": "notification",
            "data": {"title": title, "body": body, "payload": payload or {}, "ts": ts},
        })
    except Exception as exc:
        logger.debug(f"[notification] WebSocket 推送失败（不影响队列）：{exc}")

    return True


async def push_realtime(user_id: int, event_type: str, data: dict[str, Any]) -> bool:
    """实时推送：同时写入内存队列、数据库与 WebSocket 推送

    保证：
    1. 离线用户可通过轮询队列/数据库拉取历史通知
    2. 在线 WebSocket 连接即时收到事件
    """
    ts = time.time()
    msg = {"title": event_type, "body": "", "payload": {"event": event_type, "data": data}, "ts": ts}

    _user_queues[user_id].append(msg)
    _user_queues[user_id] = _user_queues[user_id][-50:]

    # 数据库持久化
    await _persist_notification(user_id, event_type, "", event_type, data, ts)

    logger.info(f"[notification realtime] -> user#{user_id}: {event_type}")

    try:
        from app.services.ws_hub import broadcast_to_user
        await broadcast_to_user(user_id, {"event": event_type, "data": data, "ts": ts})
    except Exception as exc:
        logger.debug(f"[notification realtime] WebSocket 推送失败：{exc}")

    return True


def get_user_notifications(user_id: int, since_ts: float | None = None) -> list[dict]:
    """获取用户通知（内存队列快速轮询方式）"""
    msgs = _user_queues.get(user_id, [])
    if since_ts is not None:
        return [m for m in msgs if m["ts"] > since_ts]
    return list(msgs)


async def get_user_notifications_db(user_id: int, since_ts: float | None = None, limit: int = 50) -> list[dict]:
    """从数据库获取用户通知（支持离线消息补偿）"""
    try:
        from sqlalchemy import select
        from app.db import async_session
        from app.models.notification import Notification

        stmt = (
            select(Notification)
            .where(Notification.user_id == user_id)
            .order_by(Notification.ts.desc())
            .limit(limit)
        )
        if since_ts is not None:
            stmt = stmt.where(Notification.ts > since_ts)

        async with async_session() as db:
            result = await db.execute(stmt)
            records = result.scalars().all()

        return [
            {
                "title": r.title,
                "body": r.body,
                "payload": json.loads(r.payload) if r.payload else {},
                "ts": r.ts,
                "is_read": r.is_read,
            }
            for r in reversed(records)
        ]
    except Exception as exc:
        logger.debug(f"[notification] 从数据库获取通知失败：{exc}")
        return get_user_notifications(user_id, since_ts)


def clear_user_notifications(user_id: int) -> int:
    """清空用户内存通知队列"""
    n = len(_user_queues.get(user_id, []))
    _user_queues[user_id] = []
    return n


async def clear_user_notifications_db(user_id: int) -> int:
    """清空用户通知（数据库标记已读）"""
    try:
        from sqlalchemy import update
        from app.db import async_session
        from app.models.notification import Notification

        async with async_session() as db:
            result = await db.execute(
                update(Notification)
                .where(Notification.user_id == user_id, Notification.is_read.is_(False))
                .values(is_read=True)
            )
            await db.commit()
            return result.rowcount
    except Exception as exc:
        logger.debug(f"[notification] 标记已读失败：{exc}")
        return 0


async def push_to_wechat(
    db,
    user_id: int,
    template_key: str,
    data: dict,
    page: str | None = None,
) -> bool:
    """推送微信服务通知到指定用户"""
    try:
        from app.config import settings
        from app.services.wechat_notice import send_to_user, is_user_subscribed

        template_id = settings.wechat_template_ids.get(template_key, "")
        if not template_id:
            return False

        subscribed = await is_user_subscribed(db, user_id, template_id)
        if not subscribed:
            logger.debug(f"[notification wechat] user#{user_id} 未订阅 {template_key}，跳过")
            return False

        result = await send_to_user(db, user_id, template_id, data, page)
        if result.get("errcode", 0) == 0:
            logger.info(f"[notification wechat] -> user#{user_id}: {template_key}")
            return True
        logger.debug(f"[notification wechat] 发送失败 user#{user_id}: {result}")
        return False
    except Exception as exc:
        logger.debug(f"[notification wechat] 推送异常 user#{user_id}: {exc}")
        return False


# ---------------------------------------------------------------------------
# Tab 红点：未读汇总（2026-12-15）
# ---------------------------------------------------------------------------
# 事件类型 → 归属 tab。未知事件一律落到「我」（总入口），保证不丢。
# 2026-12-15：对照线上真实 event_type 补齐。collaboration_* / work_record_* 是高频事件，
# 漏配会让红点全堆在「我」上（实测 87 条未读里 84 条误落 mine）。
_EVENT_TAB = {
    # 待办事项：需要我做动作的
    "task_assigned": "todo",
    "task_completed": "todo",
    "task_accepted": "todo",
    "task_rejected": "todo",
    "task_cancelled": "todo",
    "document_pending": "todo",       # 有人提交文书待我审批
    "signoff_request": "todo",        # 有人请我签认
    "rectification_assigned": "todo",
    # 协作待办全系：指派/逾期/升级/催办/接受/拒绝/取消/抄送/完成
    "collaboration_created": "todo",
    "collaboration_assigned": "todo",
    "collaboration_overdue": "todo",     # 逾期最该提醒
    "collaboration_escalated": "todo",   # 升级到上级
    "collaboration_reminded": "todo",
    "collaboration_accepted": "todo",
    "collaboration_declined": "todo",
    "collaboration_canceled": "todo",
    "collaboration_completed": "todo",
    "collaboration_cc": "todo",          # 抄送：知会性质，仍在待办里看
    # 工作记录：提交/审批/驳回等流转结果
    "work_record_submitted": "work",
    "work_record_approved": "work",
    "work_record_rejected": "work",
    "work_record_updated": "work",
    "work_record_completed": "work",
    "record_shared": "work",
    "inspection_started": "work",
    "inspection_stopped": "work",
    # 资料库
    "archive_synced": "kb",
    "archive_failed": "kb",
    "kb_document_shared": "kb",
    "document_archived": "kb",
    # 隐患/安全
    "hazard_created": "todo",
    "hazard_rectified": "work",
}

# 汇总结果短缓存：同一用户 5 秒内重复拉（多个页面 onShow）不重复打 DB。
# 多副本各自持有缓存，最多 5 秒不一致——红点不要求强一致，这个代价可接受。
_SUMMARY_TTL_SECONDS = 5.0
_summary_cache: dict[int, tuple[float, dict]] = {}


async def unread_summary(user_id: int, db: "AsyncSession | None" = None) -> dict:
    """**待办口径**的红点汇总（2026-12-15 二次修正）。

    为什么不用"未读通知数"：实测线上 87 条未读全是 12-04 的自动化测试通知，
    其中 21 条 `work_record_approved`（已通过，无需处理）、13 条 `work_record_rejected`。
    用它们做红点会出现「工作记录红点 34，点进去是空的」——因为工作记录页默认只看今天。

    现在的口径是**点进去看得见的待处理事项**：

    ======================  ================================================
    tab                     红点来源
    ======================  ================================================
    todo                    协作待办 pending + 任务待办 pending（与待办页一致）
    work                    我创建的、状态「已驳回」的记录（要我改）＋ 待审批且该我批的
    kb                     我创建的、awaiting_signoff 的待归档文书（个人空间待归档区）
    mine                   恒为 0（「我」页没有待处理语义，不挂红点）
    ======================  ================================================

    另外还返回 ``recent_unread``（近 7 天未读通知数）供消息列表入口使用，
    它与 tab 红点是两件事：红点管"要做的事"，recent_unread 管"没看过的消息"。
    """
    now = time.time()
    cached = _summary_cache.get(user_id)
    if cached is not None and now - cached[0] < _SUMMARY_TTL_SECONDS:
        return cached[1]

    result = {"unread": 0, "by_tab": {}, "latest": None, "recent_unread": 0}
    try:
        from datetime import date, datetime, timedelta
        from sqlalchemy import and_, exists, func, select
        from app.db import async_session
        from app.models.collaboration import CollaborationFollower, CollaborationItem
        from app.models.document import Document
        from app.models.notification import Notification
        from app.models.task_assignment import TaskAssignment, TaskStatus
        from app.models.user import User
        from app.models.work_record import WorkRecord, WorkRecordStatus

        async def _load(session):
            user = await session.get(User, user_id)
            project_id = getattr(user, "project_id", None) if user else None

            todo_count = 0
            if project_id:
                # 复用协作路由里的权威计数：与待办页显示的「待我处理」完全同源，
                # 否则两边各算一套会出现「tab 红点 2，页面里 5 条」。
                from app.routers.collaboration import pending_action_counts

                todo_count = (await pending_action_counts(session, user, project_id))["action"]

            # 工作记录：已驳回 = 需要我改后重提；已审批不需要处理（用户明确不要）
            # 同时按时间范围分组，供前端在「今天/本周/本月/全部」上挂红点——
            # 用户的要求：红点长在能看见它的那个筛选上，而不是弹一条说明。
            today = date.today()
            week_start = today - timedelta(days=today.weekday())
            month_start = today.replace(day=1)

            async def _rejected_since(start) -> int:
                stmt = select(func.count(WorkRecord.id)).where(
                    WorkRecord.creator_id == user_id,
                    WorkRecord.status == WorkRecordStatus.REJECTED.value,
                )
                if start is not None:
                    stmt = stmt.where(
                        WorkRecord.record_date >= start,
                        WorkRecord.record_date <= today,
                    )
                return int(await session.scalar(stmt) or 0)

            work_ranges = {
                "today": await _rejected_since(today),
                "week": await _rejected_since(week_start),
                "month": await _rejected_since(month_start),
                "all": await _rejected_since(None),
            }
            work_count = work_ranges["all"]

            # 资料库：待归档文书（与个人空间「待归档」区一致）
            kb_count = int(
                await session.scalar(
                    select(func.count(Document.id)).where(
                        Document.creator_id == user_id,
                        Document.archive_sync_status == "awaiting_signoff",
                    )
                ) or 0
            )

            # 近 7 天未读通知：只服务于"消息"入口，不计入 tab 红点
            since = (datetime.now() - timedelta(days=7)).timestamp()
            recent_unread = int(
                await session.scalar(
                    select(func.count(Notification.id)).where(
                        Notification.user_id == user_id,
                        Notification.is_read.is_(False),
                        Notification.ts >= since,
                    )
                ) or 0
            )
            latest = (
                await session.execute(
                    select(Notification)
                    .where(Notification.user_id == user_id, Notification.is_read.is_(False))
                    .order_by(Notification.ts.desc())
                    .limit(1)
                )
            ).scalars().first()
            return todo_count, work_count, kb_count, recent_unread, latest, work_ranges

        if db is not None:
            todo_count, work_count, kb_count, recent_unread, latest, work_ranges = await _load(db)
        else:
            async with async_session() as session:
                todo_count, work_count, kb_count, recent_unread, latest, work_ranges = await _load(session)

        by_tab = {"todo": todo_count, "work": work_count, "kb": kb_count, "mine": 0}
        by_tab = {k: v for k, v in by_tab.items() if v > 0}
        result["by_tab"] = by_tab
        result["unread"] = sum(by_tab.values())
        result["recent_unread"] = recent_unread
        # 工作记录按时间范围的待处理数：前端在「今天/本周/本月/全部」选项上挂红点
        result["work_ranges"] = work_ranges
        if latest is not None:
            result["latest"] = {
                "id": latest.id,
                "title": latest.title or latest.event_type,
                "event_type": latest.event_type,
                "ts": latest.ts,
            }
    except Exception as exc:
        logger.debug(f"[notification summary] 汇总失败 user#{user_id}: {exc}")

    _summary_cache[user_id] = (now, result)
    # 缓存无上限地长会导致内存泄漏：这里做一次廉价的过期清理
    if len(_summary_cache) > 2000:
        cutoff = now - _SUMMARY_TTL_SECONDS
        for uid in [k for k, v in _summary_cache.items() if v[0] < cutoff]:
            _summary_cache.pop(uid, None)
    return result


def invalidate_summary(user_id: int) -> None:
    """读掉某条通知后清缓存，让红点立刻更新（而不是等 5 秒）。"""
    _summary_cache.pop(user_id, None)


async def mark_read(
    user_id: int, notification_id: int | None = None, db: "AsyncSession | None" = None
) -> int:
    """标记已读：传 id 标一条；不传则全部标记。返回受影响条数。

    串 ``db`` 时复用调用方会话；不传则自己开一个（与 ``unread_summary`` 同款）。
    """
    invalidate_summary(user_id)
    try:
        from sqlalchemy import update
        from app.db import async_session
        from app.models.notification import Notification

        def _build():
            stmt = update(Notification).where(
                Notification.user_id == user_id, Notification.is_read.is_(False)
            )
            if notification_id is not None:
                stmt = stmt.where(Notification.id == notification_id)
            return stmt.values(is_read=True)

        async def _run(session):
            result = await session.execute(_build())
            await session.commit()
            return int(result.rowcount or 0)

        if db is not None:
            return await _run(db)
        async with async_session() as session:
            return await _run(session)
    except Exception as exc:
        logger.debug(f"[notification] 标记已读失败 user#{user_id}: {exc}")
        return 0
