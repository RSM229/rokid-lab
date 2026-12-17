from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.services import acceptance_checklists, acceptance_hierarchy, agent_llm_json

# 2026-12-15：验收类型按命中清单条目的「建议验收类型」带出（不再统一硬编码
# 「隐蔽工程」）。清单建议类型有三种，先语义等价映射到系统枚举：
#   质量验收→检验批、材料进场验收→进场验收、隐蔽验收→隐蔽工程。
# 映射表随代码进镜像（app/data/），与 match_config 同款模块级 fail-fast 加载。
_SUGGESTED_TYPE_PATH = Path(__file__).resolve().parents[1] / "data" / "acceptance_suggested_types.json"


def _load_suggested_types() -> dict[str, str]:
    with open(_SUGGESTED_TYPE_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not data:
        raise RuntimeError(f"acceptance_suggested_types.json 为空或结构非法: {_SUGGESTED_TYPE_PATH}")
    return data


_SUGGESTED_TYPES = _load_suggested_types()


def suggested_acceptance_type(kind: Any, no: Any) -> str:
    """按清单条目 kind+序号取系统枚举验收类型；无映射时返回空串。"""
    key = f"{str(kind or '').strip()}:{str(no or '').strip()}"
    return _SUGGESTED_TYPES.get(key, "")

# 用户明确要求改工序的信号——此时不锁锚点，尊重用户改选。
_CHANGE_PROC_RE = re.compile(
    r"改成|改为|换成|重选|重新选|刚才选错|选错了|搞错了|不是.*(?:而是|是)|实际(?:是|应为)|应该是"
)
from app.services.acceptance_hybrid import hybrid_search

# 🔴 2026-12-15 多轮验收工序锚点：用户首轮说「记录验收工作：混凝土浇筑」
# 已 matched 到「混凝土结构…」，次轮只补「房梁」时若重新检索，候选池被
# 「房梁」改写 → LLM 重选成「混凝土浇筑前的钢筋隐蔽验收」，要点全错。
# 锚点从会话事件流里最近一次成功的 resolve_acceptance_scope 结果提取：
# 工具调用结果和预取注入都已落库（agent_session_events），无需新增表。


def _anchor_from_result(result: Any) -> dict[str, Any] | None:
    """从 resolve_acceptance_scope 的返回 dict 提取可复用的已确认工序。

    🔴 2026-12-15：事件流里落库的是工具 handler 的**包装结果**
    （`_ok(reply, data=...)` → `{ok, reply, data:{status, selected, ...}}`），
    真正的 status/selected 在 `result["data"]` 下；旧版只读顶层导致锚点
    永远提取不到、多轮补部位仍漂移。顶层结构与 data 结构都兼容。
    """
    if not isinstance(result, dict):
        return None
    payload = result
    if "data" in result and isinstance(result.get("data"), dict):
        payload = result["data"]
    if str(payload.get("status") or "") != "matched":
        return None
    selected = payload.get("selected") or {}
    proc = _clean(selected.get("key_process") or "", 120)
    source_id = _clean(selected.get("source_id") or "", 200)
    if not proc and not source_id:
        return None
    return {
        "key_process": proc,
        "source_id": source_id,
        "kind": _clean(selected.get("kind") or "", 10),
        "division": _clean(selected.get("division") or "", 120),
        "check_points": [str(p).strip() for p in (selected.get("check_points") or [])
                         if str(p).strip()],
    }


async def load_confirmed_anchor(
    db: Any, *, user_id: int, project_id: int | None, conversation_id: str | None,
) -> dict[str, Any] | None:
    """读会话事件流，取最近一次已确认的验收工序锚点；任何异常静默返回 None。"""
    if not db or not conversation_id:
        return None
    try:
        from app.services import agent_session_events

        events = await agent_session_events.load_events(
            db, user_id=int(user_id), project_id=project_id,
            conversation_id=str(conversation_id)[:64],
        )
    except Exception:  # noqa: BLE001 锚点失败不影响主流程
        return None
    for event in reversed(events):
        data = event.data_json if isinstance(event.data_json, dict) else {}
        if event.type == "tool/result" and data.get("tool") == "resolve_acceptance_scope":
            anchor = _anchor_from_result(data.get("result"))
            if anchor:
                return anchor
        if event.type == "assistant/tool_call" and data.get("tool") == "resolve_acceptance_scope":
            # 工具结果被裁剪时，参数里至少还有 message——不足以当锚点，跳过。
            continue
    return None


def _clean(text: Any, limit: int = 4000) -> str:
    return str(text or "").strip()[:limit]


def search_acceptance_items(
    query: str,
    *,
    project: Any = None,
    prefer_kind: str | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """从本地验收清单检索候选工序/验收要点（证据来源，不做业务猜测）。"""
    q = _clean(query, 500)
    if not q:
        return {"ok": False, "items": [], "reason": "empty_query", "query": ""}
    kind = prefer_kind if prefer_kind in ("房建", "市政") else None
    if not kind and project is not None:
        explicit = str(getattr(project, "eng_type", "") or "").strip()
        if explicit in ("房建", "市政"):
            kind = explicit
    # 混合检索（BM25 + 向量 + 层级加成）优先；任何一层不可用自动降级，
    # 全部不可用时回退词法路径，保证检索链路永不因模型缺失而空手。
    hits: list[dict[str, Any]] = []
    try:
        hits = hybrid_search(q, limit=max(limit * 4, 20), prefer_kind=kind)
    except Exception:  # noqa: BLE001 混合层异常不阻断，回退词法路径
        hits = []
    if not hits:
        hits = acceptance_checklists.search(q, limit=max(limit * 4, 20), prefer_kind=kind)
    hits, branch_hints = acceptance_hierarchy.narrow_hits(q, hits)
    if not hits:
        hits = hybrid_search(q, limit=max(limit, 5), prefer_kind=kind) or acceptance_checklists.search(
            q, limit=max(limit, 5), prefer_kind=kind)
    items: list[dict[str, Any]] = []
    for hit in hits[: max(1, limit)]:
        points = [line.strip() for line in str(hit.get("points") or "").split("\n") if line.strip()]
        items.append({
            "source_id": f"acceptance:{hit.get('kind', '')}:{hit.get('no', '')}:{hit.get('item', '')}",
            "kind": hit.get("kind"),
            "no": hit.get("no"),
            "unit": hit.get("unit"),
            "division": hit.get("div"),
            "key_process": hit.get("item"),
            "check_points": points,
            "check_points_text": str(hit.get("points") or ""),
        })
    return {"ok": bool(items), "query": q, "prefer_kind": kind, "branch_hints": branch_hints, "items": items}


async def resolve_acceptance_scope(
    *,
    message: str,
    material: str = "",
    project: Any = None,
    prefer_kind: str | None = None,
    confirmed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """路线A：检索候选证据 + LLM 结构化理解，不使用规则兜底猜测。

    🔴 2026-12-15：多轮补信息（如首轮「混凝土浇筑」→次轮「房梁」）时，
    confirmed 传上一轮已确认工序——检索 query 拼该工序名防止候选池漂移，
    prompt 明确工序已确认不得重选，并把锚条目提到候选首位。
    """
    query = " ".join(part for part in (_clean(message, 500), _clean(material, 800)) if part).strip()
    anchor_proc = _clean((confirmed or {}).get("key_process") or "", 120)
    anchor_source = _clean((confirmed or {}).get("source_id") or "", 200)
    search_query = " ".join(x for x in (anchor_proc, query) if x).strip() if anchor_proc else query
    search = search_acceptance_items(search_query, project=project, prefer_kind=prefer_kind, limit=6)
    items = search.get("items") or []
    # 锚条目置顶（source_id 精确匹配），确保 LLM 首要看到已确认工序。
    if anchor_source and items:
        anchored = [x for x in items if x.get("source_id") == anchor_source]
        rest = [x for x in items if x.get("source_id") != anchor_source]
        items = anchored + rest
    if not items:
        return {
            "ok": False,
            "status": "no_match",
            "query": query,
            "prefer_kind": search.get("prefer_kind"),
            "candidates": [],
            "selected": None,
            "missing_fields": [],
            "ask_user": "本地验收清单里没有命中可确认的候选工序。请补充关键工序/检验批名称、部位或工程类型，我再按你补充的信息匹配对应验收要点。",
            "evidence": [],
        }

    # 🔴 2026-12-10 路线A（用户指令：不要兜底，判断交给大模型）：
    # 不做服务端精确锁定/双保险。用户原话工序名优先于项目工程类型，
    # 该规则写在 prompt 规则 4 里由模型执行，服务端不覆盖模型判断。
    _anchor_block = ""
    if anchor_proc:
        _anchor_block = (
            "\n🔴 多轮续办硬约束：用户上一轮已确认关键工序为「" + anchor_proc + "」，"
            "本轮用户只是在补充部位/结论等信息。必须继续使用该已确认工序及其验收要点，"
            "不得因为本轮只说了部位词（如「房梁」「底板」）就改选其他工序。"
            "除非用户明确说「改成XX工序/刚才选错了」，否则 selected_index 必须指向该已确认工序。\n"
        )
    prompt = (
        "你是工程监理助手。任务：根据用户描述/现场观察，从候选验收条目中判断本次关键工序与验收范围。"
        "必须遵守：\n"
        + _anchor_block +
        "1) 只能依据给定候选条目和用户/材料中的信息判断，不能编造候选之外的工序、验收要点或规范结论。\n"
        "2) 没有水印时，不要臆测水印字段；缺失信息通过 missing_fields 和 ask_user 明确指出。\n"
        "3) 若信息不足以唯一确定，selected_index=null，ask_user 一次只问最关键的1个问题。"
        "🔴 禁止在 ask_user 里列举具体候选值或举例具体部位/桩号（如「承台」「底板 K+000 段」），"
        "也禁止空问「属于上面哪一项」——用户看不到候选清单，只看到你这一句话；"
        "需要区分候选时用「这次做的是哪个工序/部位」这类问法，举例一律用〈部位〉〈桩号〉占位符。\n"
        "4) 用户原话里说出的工序名是第一优先级证据：项目工程类型只是检索偏好，"
        "与用户原话冲突时必须按用户原话选条目，不得据此改选其他工序或判 ambiguous。"
        "用户说出的工序名（如「钢筋笼隐蔽」「桩基础钢筋笼」）即视为关键工序与关键部位都已确认，"
        "不得再以「具体桩号/部位编号缺失」为由判 ambiguous 或追问。\n"
        "5) 以下字段不属于用户缺口，一律不写进 missing_fields、不在 ask_user 里追问：\n"
        "   - 验收时间：系统按当前时间自动记录。\n"
        "   - 验收类型：由系统按命中清单条目的建议验收类型带出，"
        "你不需要判断，acceptance_type 可留空。\n"
        "   - 参与人员：材料没写就留空（后续环节按项目默认配置带出）。\n"
        "   - acceptance_target（验收部位/桩号）：工序名已给出时视为已确认；"
        "确实缺失也只作待填，不作为阻塞建档的必问缺口。\n"
        "6) 只输出 JSON 对象。\n"
        "JSON字段："
        "selected_index(1-based整数或null), "
        "confidence(0到1数字), "
        "reason(简短依据), "
        "key_process(字符串), "
        "acceptance_type(\"隐蔽工程\"|\"检验批\"|\"进场验收\"|\"分项工程验收\"|\"分部工程验收\"|\"单位工程验收\"|\"竣工验收\"|\"预验收\"|\"\"), "
        "acceptance_target(字符串), "
        "participants(字符串,本次验收实际到场人员；材料没写就留空), "
        "missing_fields(字符串数组，只能包含:key_process,acceptance_target,result,evidence), "
        "ask_user(字符串), "
        "user_confirmed_fields(对象,可选)。\n\n"
        f"用户描述：{_clean(message, 1200)}\n"
        f"图片/材料观察（可能不完整）：{_clean(material, 1800)}\n"
        f"项目工程类型(仅当明确给出)：{_clean(search.get('prefer_kind') or '', 20)}\n"
        f"候选验收条目（唯一证据来源）：{_compact_candidates(items)}"
    )
    decision = await agent_llm_json.llm_json(prompt, system="只输出JSON对象。不要编造候选外信息。", temperature=0.1) or {}

    selected_item = _pick_selected_item(decision.get("selected_index"), items)
    # 🔴 确定性兜底：多轮续办且锚条目在候选里、用户未明确要求改工序时，
    # 强制锁定已确认工序——prompt 约束不足以 100% 保证模型不重选。
    _locked = False
    if anchor_proc and selected_item is not None and not _CHANGE_PROC_RE.search(message or ""):
        _anchored_item = next(
            (x for x in items if x.get("source_id") == anchor_source), None
        ) if anchor_source else next(
            (x for x in items if str(x.get("key_process") or "") == anchor_proc), None
        )
        if _anchored_item is not None:
            selected_item = _anchored_item
            decision["reason"] = "多轮续办：沿用上一轮已确认工序"
            _locked = True
    confidence = _float(decision.get("confidence"), 0.0)
    missing_fields = _normalize_missing(decision.get("missing_fields"))
    ask_user = _clean(decision.get("ask_user"), 300)
    reason = _clean(decision.get("reason"), 300)
    acceptance_type = _clean(decision.get("acceptance_type"), 30)
    acceptance_target = _clean(decision.get("acceptance_target"), 120)
    key_process = _clean(decision.get("key_process"), 120)

    selected = None
    if selected_item:
        # 2026-12-15：验收类型按命中清单条目的建议类型带出（服务端确定性覆盖
        # LLM 硬编码的「隐蔽工程」），保证与省统表/下拉枚举一致。
        # 无映射（理论不会发生，320 条全覆盖）时保留 LLM 值兜底。
        suggested = suggested_acceptance_type(
            selected_item.get("kind"), selected_item.get("no"))
        selected = {
            "kind": selected_item.get("kind"),
            "division": selected_item.get("division"),
            "sub_item": selected_item.get("division"),
            # 🔴 锁定时不能让 LLM 返回的错误工序名覆盖锚条目（生产实踩）。
            "key_process": (selected_item.get("key_process") if _locked
                            else (key_process or selected_item.get("key_process"))),
            "acceptance_type": suggested or acceptance_type,
            "acceptance_target": acceptance_target,
            "participants": _clean(decision.get("participants"), 120) or None,
            "check_points": selected_item.get("check_points") or [],
            "check_points_text": selected_item.get("check_points_text") or "",
            "confidence": round(max(0.0, min(1.0, confidence)), 2),
            "reason": reason,
            "source_id": selected_item.get("source_id"),
            "source_no": selected_item.get("no"),
        }
    status = "matched" if selected_item else "ambiguous"
    return {
        "ok": True,
        "status": status,
        "query": query,
        "prefer_kind": search.get("prefer_kind"),
        "selected": selected,
        "candidates": [_candidate(item) for item in items],
        "missing_fields": missing_fields,
        "ask_user": ask_user,
        "reason": reason,
        "evidence": [selected_item] if selected_item else [],
    }


def _pick_selected_item(value: Any, items: list[dict[str, Any]]) -> dict[str, Any] | None:
    idx: int | None = None
    if isinstance(value, int):
        idx = value
    elif isinstance(value, str) and value.strip().isdigit():
        idx = int(value.strip())
    if idx is None or idx < 1 or idx > len(items):
        return None
    return items[idx - 1]


def _candidate(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_id": item.get("source_id"),
        "kind": item.get("kind"),
        "no": item.get("no"),
        "division": item.get("division"),
        "key_process": item.get("key_process"),
        "check_points": item.get("check_points") or [],
    }


def _compact_candidates(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i, item in enumerate(items, 1):
        points = item.get("check_points") or []
        out.append({
            "index": i,
            "kind": item.get("kind"),
            "division": item.get("division"),
            "key_process": item.get("key_process"),
            "check_points": points[:8],
        })
    return out


def _normalize_missing(value: Any) -> list[str]:
    # 与 resolve prompt 规则 5 同源：验收类型/时间/参与人员由系统或后续
    # 环节带出，不属于用户缺口；LLM 即使输出也会在此被过滤为无效字段。
    # 2026-12-14：部位不再反复追问的口径写在 resolve prompt 规则 4/5（引导
    # LLM 不再把工序名已给出时的 acceptance_target 当缺口），服务端仍按路线A
    # 原样透传 LLM 判断，不在此硬过滤。
    allowed = {
        "key_process", "acceptance_target", "result", "evidence",
    }
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        v = _clean(item, 40)
        if v in allowed and v not in out:
            out.append(v)
    return out


def _float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
