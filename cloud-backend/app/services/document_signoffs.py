"""业务签认位置、岗位与提交校验。签认必须使用本人签章和密码。"""
import enum
from fastapi import HTTPException
from sqlalchemy import select
from app.models.document_signoff import DocumentSignoff
from app.models.project_member import ProjectMember
from app.models.user import User, UserRole

class SignoffSlot(str, enum.Enum):
    INSPECTOR = "inspector"
    REVIEWER = "reviewer"
    SUPERVISOR = "supervisor"
    CHIEF = "chief"
    ACCEPTOR = "acceptor"
    PROJECT_SEAL = "project_seal"


SENIOR_ROLES = frozenset({
    UserRole.CHIEF_SUPERVISOR.value, UserRole.DEPUTY_CHIEF.value,
})
PROFESSIONAL_ROLES = SENIOR_ROLES | {UserRole.SPECIAL_SUPERVISOR.value}

SLOTS = {
    SignoffSlot.INSPECTOR.value: ("检查/记录人", "bottom-left"),
    SignoffSlot.REVIEWER.value: ("复核人", "bottom-right"),
    SignoffSlot.SUPERVISOR.value: ("专业监理工程师", "bottom-left"),
    SignoffSlot.CHIEF.value: ("总监理工程师或代表", "bottom-right"),
    SignoffSlot.ACCEPTOR.value: ("验收人", "bottom-left"),
    SignoffSlot.PROJECT_SEAL.value: ("项目监理机构用章", "top-right"),
}


def required_slots_for(doc):
    # 用户明确选择保留既有表式的必签要求（2026-10-12）。
    form_code = getattr(doc, "form_code", None)
    if form_code in {"gdaq_30306_weida", "gdaq_30305_qizhong"}:
        return {SignoffSlot.SUPERVISOR.value}
    if form_code == "witness_record":
        return {SignoffSlot.INSPECTOR.value}
    if doc.doc_type == "验收记录":
        return {SignoffSlot.ACCEPTOR.value}
    if form_code == "gd_b_220_rizhi":
        return {SignoffSlot.INSPECTOR.value}
    if form_code == "gd_b_221_yuebao":
        return {SignoffSlot.CHIEF.value, SignoffSlot.PROJECT_SEAL.value}
    if doc.doc_type in ("旁站记录", "巡视记录"):
        return {SignoffSlot.INSPECTOR.value}
    if doc.doc_type == "平行检查记录":
        return {SignoffSlot.INSPECTOR.value}
    if doc.doc_type == "监理日志":
        return {SignoffSlot.INSPECTOR.value}
    if form_code in {"gd_b_215_tongzhi", "gdaq_30308_yinhuan"} or "通知单" in doc.doc_type:
        # 通知单的项目章必签；人员签名按表式为“总监（代表）/专业监理工程师”任选其一。
        return {SignoffSlot.PROJECT_SEAL.value}
    return set()


def required_any_slot_groups_for(doc):
    """返回每组至少完成一个的签认槽位。"""
    form_code = getattr(doc, "form_code", None)
    if form_code in {"gd_b_215_tongzhi", "gdaq_30308_yinhuan"} or "通知单" in doc.doc_type:
        return ({SignoffSlot.SUPERVISOR.value, SignoffSlot.CHIEF.value},)
    return ()


def slots_for(doc):
    kind = doc.doc_type
    form_code = getattr(doc, "form_code", None)
    if kind == "监理日记" or form_code == "jianli_riji":
        # 日记是个人当日汇总（.md 文本），不是正式表式文书：无签认槽位。
        return []
    if form_code in {"gdaq_30306_weida", "gdaq_30305_qizhong"}:
        return [SignoffSlot.SUPERVISOR.value, SignoffSlot.CHIEF.value]
    if form_code == "witness_record":
        return [SignoffSlot.INSPECTOR.value]
    if kind == "验收记录":
        return [SignoffSlot.ACCEPTOR.value]
    if form_code == "gd_b_220_rizhi":
        return [SignoffSlot.INSPECTOR.value, SignoffSlot.SUPERVISOR.value, SignoffSlot.CHIEF.value]
    if form_code == "gd_b_221_yuebao":
        return [SignoffSlot.CHIEF.value, SignoffSlot.PROJECT_SEAL.value]
    if kind == "平行检查记录":
        return [SignoffSlot.INSPECTOR.value, SignoffSlot.REVIEWER.value]
    if kind in ("巡视记录", "旁站记录"):
        return [SignoffSlot.INSPECTOR.value]
    if kind == "监理日志":
        return [SignoffSlot.INSPECTOR.value, SignoffSlot.SUPERVISOR.value, SignoffSlot.CHIEF.value]
    if "通知单" in kind:
        return [SignoffSlot.SUPERVISOR.value, SignoffSlot.CHIEF.value, SignoffSlot.PROJECT_SEAL.value]
    return [SignoffSlot.SUPERVISOR.value, SignoffSlot.CHIEF.value]


async def current_signoffs(db, doc):
    return list((await db.execute(select(DocumentSignoff).where(
        DocumentSignoff.document_id == doc.id,
        DocumentSignoff.revision == (doc.content_revision or 1),
    ).order_by(DocumentSignoff.signed_at))).scalars().all())


def current_offline_signoffs(doc) -> dict[str, dict]:
    content = doc.content if isinstance(getattr(doc, "content", None), dict) else {}
    revision = doc.content_revision or 1
    rows = content.get("offline_signoffs")
    if not isinstance(rows, list):
        return {}
    return {
        str(row.get("slot")): row
        for row in rows
        if isinstance(row, dict)
        and row.get("status") == "completed"
        and row.get("mode") == "offline"
        and row.get("revision") == revision
        and row.get("slot")
    }


async def assert_required_signoffs(db, doc):
    signed = {s.slot for s in await current_signoffs(db, doc)}
    signed.update(current_offline_signoffs(doc))
    missing = required_slots_for(doc) - signed
    missing_groups = [group for group in required_any_slot_groups_for(doc) if not signed.intersection(group)]
    if missing or missing_groups:
        labels = [SLOTS[s][0] for s in sorted(missing)]
        labels.extend("/".join(SLOTS[s][0] for s in sorted(group)) + "（任选一人）"
                      for group in missing_groups)
        raise HTTPException(400, "请先完成必签项：" + "、".join(labels))


async def assert_slot_authorized(db, doc, user, slot):
    if slot not in slots_for(doc):
        raise HTTPException(400, "该文书没有此签认位置")
    member = (await db.execute(select(ProjectMember).where(
        ProjectMember.project_id == doc.project_id,
        ProjectMember.user_id == user.id,
        ProjectMember.left_at.is_(None),
    ))).scalar_one_or_none()
    roles = ({member.role, *(member.extra_roles or [])} if member else set())
    senior = SENIOR_ROLES
    professional = PROFESSIONAL_ROLES
    if slot == SignoffSlot.CHIEF.value and not roles.intersection(senior):
        raise HTTPException(403, "总监签认须由本项目总监或总监代表操作")
    if slot == SignoffSlot.SUPERVISOR.value and not roles.intersection(professional):
        raise HTTPException(403, "专业签认须由本项目专业监理工程师或总监操作")
    if slot == SignoffSlot.REVIEWER.value:
        if not roles.intersection(professional):
            raise HTTPException(403, "复核须由本项目专业监理工程师或总监操作")
        signed = await current_signoffs(db, doc)
        if any(s.slot == SignoffSlot.INSPECTOR.value and s.signer_id == user.id for s in signed):
            raise HTTPException(403, "检查人与复核人不能是同一人")
    if slot in (SignoffSlot.INSPECTOR.value, SignoffSlot.ACCEPTOR.value) and not member:
        raise HTTPException(403, "签认人须是本项目在岗成员")
    permission = (
        "acceptance" if slot == SignoffSlot.ACCEPTOR.value or getattr(doc, "form_code", None) == "witness_record"
        else "station" if doc.doc_type == "旁站记录"
        else "inspection"
    )
    if slot in (SignoffSlot.INSPECTOR.value, SignoffSlot.ACCEPTOR.value) and not user.has_permission(permission):
        raise HTTPException(403, "当前项目岗位无权签认该类记录")
    if slot == SignoffSlot.PROJECT_SEAL.value and not user.has_permission("document_approve"):
        raise HTTPException(403, "项目用章需要文书签发权限")



# ---------------------------------------------------------------------------
# 签认链（2026-12-14 双空间改造）
# ---------------------------------------------------------------------------
# 链顺序按规范：实施/记录 → 复核/专监 → 总监 → 用章。
# "任选一人"组（如通知单的专监/总监）视为一个节点，任一人签即整组完成。
CHAIN_ORDER = (
    SignoffSlot.INSPECTOR.value,
    SignoffSlot.ACCEPTOR.value,
    SignoffSlot.REVIEWER.value,
    SignoffSlot.SUPERVISOR.value,
    SignoffSlot.CHIEF.value,
    SignoffSlot.PROJECT_SEAL.value,
)


def signoff_chain_nodes(doc) -> list[list[str]]:
    """返回本文档的签认链，每个元素是一个节点（组内任选一人）。"""
    required = set(required_slots_for(doc))
    for group in required_any_slot_groups_for(doc):
        required.update(group)
    # 「任选一人」组优先成节点，避免被拆成两个串行节点。
    # 节点内按 CHAIN_ORDER 排序，保证输出确定性（集合无序会导致测试与 UI 抖动）。
    nodes: list[list[str]] = [
        sorted(group, key=lambda slot: CHAIN_ORDER.index(slot))
        for group in required_any_slot_groups_for(doc)
    ]
    grouped = {slot for group in nodes for slot in group}
    for slot in CHAIN_ORDER:
        if slot in required and slot not in grouped:
            nodes.append([slot])
    # required 为空的历史文书（如日记）：无签认链，由调用方直接归档
    return nodes


async def signed_slot_set(db, doc) -> set[str]:
    """当前版本已完成的槽位（含线下签认）。"""
    signed = {row.slot for row in await current_signoffs(db, doc)}
    signed.update(current_offline_signoffs(doc))
    return signed


def node_satisfied(node: list[str], signed: set[str]) -> bool:
    return bool(set(node) & signed)


async def next_pending_node(db, doc) -> list[str] | None:
    """返回签认链中第一个未完成节点；全部完成返回 None。"""
    signed = await signed_slot_set(db, doc)
    for node in signoff_chain_nodes(doc):
        if not node_satisfied(node, signed):
            return node
    return None


async def chain_complete(db, doc) -> bool:
    return await next_pending_node(db, doc) is None


async def candidates_for_slot(db, doc, slot: str) -> list[dict]:
    """按签认位权限筛出本项目可用签认人，供「送签」弹层展示。

    复用 assert_slot_authorized 做硬校验，确保弹层里的人一定能签；
    临时切换 project_id / effective_permissions 后严格还原，避免污染会话。
    """
    from app.services.permissions import attach_effective_permissions

    rows = (
        await db.execute(
            select(User, ProjectMember)
            .join(ProjectMember, ProjectMember.user_id == User.id)
            .where(
                ProjectMember.project_id == doc.project_id,
                ProjectMember.left_at.is_(None),
                User.is_active.is_(True),
            )
            .order_by(User.id)
        )
    ).all()
    candidates: list[dict] = []
    for user, member in rows:
        previous_project_id = user.project_id
        previous_permissions = getattr(user, "effective_permissions", None)
        user.project_id = doc.project_id
        try:
            await attach_effective_permissions(user, db)
            try:
                await assert_slot_authorized(db, doc, user, slot)
            except HTTPException:
                continue
            candidates.append({
                "user_id": user.id,
                "real_name": user.real_name or user.username,
                "username": user.username,
                "role": member.role,
            })
        finally:
            user.project_id = previous_project_id
            if previous_permissions is None:
                user.__dict__.pop("effective_permissions", None)
            else:
                user.effective_permissions = previous_permissions
    return candidates


# ---------------------------------------------------------------------------
# 自由签名（2026-12-14 定稿）：放开岗位硬校验，改为「记录 + 软提示」
# ---------------------------------------------------------------------------

async def assert_slot_signable(db, doc, user, slot: str) -> str | None:
    """自由签名模式下的校验：只挡真正危险的情况，岗位不符只返回软提示。

    保留的硬约束：
      1. 签认位置必须是该文书表式存在的槽位（防止乱签不存在的栏位）
      2. 签认人必须是本项目在岗成员（防止外部人员签）
      3. 检查人与复核人不能是同一人（防止自签自审）
    放开的约束（改为软提示）：岗位与签认位不匹配、用章权限、专业能力权限。
      签名只记录"谁签的"，权威度由看的人自己判断。

    返回：岗位不符的提示文本（可为 None），前端可选择性展示。
    """
    if slot not in slots_for(doc):
        raise HTTPException(400, "该文书没有此签认位置")
    member = (await db.execute(select(ProjectMember).where(
        ProjectMember.project_id == doc.project_id,
        ProjectMember.user_id == user.id,
        ProjectMember.left_at.is_(None),
    ))).scalar_one_or_none()
    if not member:
        raise HTTPException(403, "签认人须是本项目在岗成员")
    # 检查人与复核人不能同一人（保留硬约束）
    if slot == SignoffSlot.REVIEWER.value:
        signed = await current_signoffs(db, doc)
        if any(s.slot == SignoffSlot.INSPECTOR.value and s.signer_id == user.id for s in signed):
            raise HTTPException(403, "检查人与复核人不能是同一人")
    if slot == SignoffSlot.INSPECTOR.value and any(
        s.slot == SignoffSlot.REVIEWER.value and s.signer_id == user.id
        for s in await current_signoffs(db, doc)
    ):
        raise HTTPException(403, "复核人不能回过头来签检查人")

    # 岗位软提示：不拦截，只告诉前端「这个位置通常是某岗位签」
    roles = {member.role, *(member.extra_roles or [])}
    advice = None
    if slot == SignoffSlot.CHIEF.value and not roles.intersection(SENIOR_ROLES):
        advice = "总监签发位通常由总监或总监代表签署，当前签认人不是该岗位。"
    elif slot == SignoffSlot.SUPERVISOR.value and not roles.intersection(PROFESSIONAL_ROLES):
        advice = "专业签认位通常由专业监理工程师或以上岗位签署。"
    elif slot == SignoffSlot.REVIEWER.value and not roles.intersection(PROFESSIONAL_ROLES):
        advice = "复核位通常由专业监理工程师或以上岗位签署。"
    elif slot == SignoffSlot.PROJECT_SEAL.value and not user.has_permission("document_approve"):
        advice = "项目用章通常需要具备文书签发权限的人员操作。"
    return advice


# 徽标/按钮用的短标签：完整标签太长（「总监理工程师或代表」），列表里放不下。
SLOT_SHORT_LABELS = {
    SignoffSlot.INSPECTOR.value: "检查人",
    SignoffSlot.REVIEWER.value: "复核人",
    SignoffSlot.SUPERVISOR.value: "专业监理工程师",
    SignoffSlot.CHIEF.value: "总监",
    SignoffSlot.ACCEPTOR.value: "验收人",
    SignoffSlot.PROJECT_SEAL.value: "项目章",
}


async def my_signoff_state(db, doc, user) -> dict:
    """当前用户在这份文书上「能做什么」，供前端渲染徽标与主按钮。

    口径（2026-12-15 定稿）：**权限是硬门槛，顺序是软引导**。
      * 能不能签 —— 由 ``assert_slot_authorized`` 判定，和真正签认时的校验同源，
        前端不再自己推断权限，避免两边各算一套再次打架。
      * 什么时候轮到 —— ``next_pending_node`` 只用来提示"下一环通常是某岗位"，
        不拦截；用户可以先签自己能签的位置。

    返回结构（前端按 ``primary_action`` 直接换按钮，不猜）：

        {
          "can_sign": bool,                 # 是否存在「我签得动」的未完成槽位
          "signable_slots": [{key,label}],  # 我能签的位置
          "next_slot": {key,label}|None,    # 签认链下一环（不拦截）
          "is_next_for_me": bool,           # 下一环正好是我
          "can_decide_archive": bool,       # 创建人或有签发权限
          "primary_action": "sign"|"request_sign"|"archive"|"readonly",
          "reason": str|None,               # 不能签时的原因（可直接展示）
          "blocked_slots": [{key,label,reason}],
        }
    """
    signed = await signed_slot_set(db, doc)
    signable: list[str] = []
    blocked: list[dict] = []
    for slot in slots_for(doc):
        if slot in signed:
            continue
        try:
            await assert_slot_authorized(db, doc, user, slot)
        except HTTPException as exc:
            blocked.append({
                "key": slot,
                "label": SLOTS.get(slot, (slot,))[0],
                "reason": str(exc.detail),
            })
            continue
        signable.append(slot)

    node = await next_pending_node(db, doc)
    next_slot = node[0] if node else None
    can_decide_archive = bool(
        doc.creator_id == user.id or user.has_permission("document_approve")
    )

    if signable:
        primary_action = "sign"
    elif node is not None:
        # 还有未完成的签认位，但都不是我能签的 → 交给该签的人
        primary_action = "request_sign"
    elif can_decide_archive:
        # 签认链已走完（或无签认位），该决定去向
        primary_action = "archive"
    else:
        primary_action = "readonly"

    reason = None
    if not signable and node is not None:
        for item in blocked:
            if item["key"] == next_slot:
                reason = item["reason"]
                break
        if reason is None and blocked:
            reason = blocked[0]["reason"]

    return {
        "can_sign": bool(signable),
        "signable_slots": [
            {"key": slot, "label": SLOTS.get(slot, (slot,))[0]} for slot in signable
        ],
        "next_slot": (
            {"key": next_slot, "label": SLOTS.get(next_slot, (next_slot,))[0]}
            if next_slot else None
        ),
        "is_next_for_me": bool(next_slot and next_slot in signable),
        "can_decide_archive": can_decide_archive,
        "primary_action": primary_action,
        "reason": reason,
        "blocked_slots": blocked,
    }


async def project_archive_advice(db, doc) -> dict:
    """存入项目库前的软提示：列出缺失的「关键签认位」。

    不拦截，只提示。用户可选择继续存入。权威度由签名列表自然呈现。
    关键位 = 总监签发(chief) / 项目章(project_seal)；
    若该文书表式根本没有这些位，则不提示。
    """
    from app.services.document_signoffs import signed_slot_set

    slots = set(slots_for(doc))
    signed = await signed_slot_set(db, doc)
    missing = []
    if SignoffSlot.CHIEF.value in slots and SignoffSlot.CHIEF.value not in signed:
        missing.append("总监签发")
    if SignoffSlot.PROJECT_SEAL.value in slots and SignoffSlot.PROJECT_SEAL.value not in signed:
        missing.append("项目监理机构用章")
    if not signed:
        missing.insert(0, "任何签认")
    return {
        "needs_confirm": bool(missing),
        "missing": missing,
        "message": (
            "这份文书尚缺：" + "、".join(missing) +
            "。存入项目资料库后所有项目成员可见，确定继续吗？"
        ) if missing else None,
        "signatures": [
            {"slot": slot, "label": SLOTS.get(slot, (slot,))[0]}
            for slot in CHAIN_ORDER if slot in signed
        ],
    }
