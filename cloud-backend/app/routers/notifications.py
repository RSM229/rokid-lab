"""通知与未读红点路由（2026-12-15）。

设计取向：**性能与稳定优先**
  * 不给前端做定时轮询；由页面 `onShow` 拉一次 ``summary``，空闲时零请求。
  * ``summary`` 用单条聚合 SQL（GROUP BY event_type），成本与未读条数无关；
    另带 5 秒进程内短缓存，多个页面短时间内重复拉不会重复打库。
  * 任何异常都退化成"全 0"，红点坏了不能连累页面。
  * 跨副本不要求强一致：多副本各自缓存最多差 5 秒，用户感知不到。
"""
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models.notification import Notification
from app.models.user import User
from app.routers.auth import get_current_user
from app.services.notification import invalidate_summary, mark_read, unread_summary

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/summary")
async def notification_summary(user: User = Depends(get_current_user)):
    """未读汇总：总未读 + 按 tab 的红点分布 + 最新一条。

    前端把它挂到 tab-bar 的 badges 上：``{ todo: 2, kb: 1 }``。
    """
    return await unread_summary(user.id)


@router.get("")
async def list_notifications(
    limit: int = Query(50, ge=1, le=200),
    unread_only: bool = Query(False),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """我的通知列表（新→旧）。用于点红点后的消息页。"""
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = (
        await db.execute(stmt.order_by(Notification.ts.desc()).limit(limit))
    ).scalars().all()
    items = []
    for row in rows:
        try:
            payload = json.loads(row.payload) if row.payload else {}
        except (json.JSONDecodeError, TypeError):
            payload = {}
        items.append({
            "id": row.id,
            "title": row.title or row.event_type,
            "body": row.body or "",
            "event_type": row.event_type,
            "payload": payload,
            "is_read": bool(row.is_read),
            "ts": row.ts,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        })
    return {"total": len(items), "items": items}


class MarkReadRequest(BaseModel):
    """不传 id = 全部标记已读。"""

    id: int | None = None


@router.post("/read")
async def mark_notifications_read(
    req: MarkReadRequest = MarkReadRequest(),
    user: User = Depends(get_current_user),
):
    """标记已读并立刻让红点刷新（不依赖 5 秒缓存过期）。"""
    changed = await mark_read(user.id, req.id)
    summary = await unread_summary(user.id)
    return {"changed": changed, **summary}


@router.delete("/{notification_id}")
async def delete_notification(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删除单条通知（只能删自己的）。"""
    row = await db.get(Notification, notification_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "通知不存在")
    await db.delete(row)
    await db.commit()
    invalidate_summary(user.id)
    return await unread_summary(user.id)
