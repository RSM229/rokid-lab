"""多轮验收工序锚点回归（2026-12-15 房梁/混凝土浇筑截图 bug）。

线上实况：首轮「记录验收工作：混凝土浇筑」matched 到「混凝土结构…」，
次轮只补「房梁」却重选成「混凝土浇筑前的钢筋隐蔽验收」，要点全错。
本测试固化：已确认工序在续办轮次必须锁定，用户明确改工序时才放行。
"""
from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest import mock

from app.services import agent_acceptance_scope as scope_mod
from app.services import acceptance_checklists


ANCHOR = {
    "key_process": "混凝土结构（含脚手架、模板、钢筋、预应力）",
    "source_id": "acceptance:市政:3:混凝土结构（含脚手架、模板、钢筋、预应力）",
    "kind": "市政",
    "division": "主体结构",
    "check_points": [
        "① 按房屋建筑工程“主体结构·混凝土结构”相关关键工序实施举牌验收；",
        "② 核查模板支撑体系、钢筋规格间距保护层、混凝土浇筑养护及预应力张拉压浆质量。",
    ],
}


def _fake_llm(decision):
    async def _llm_json(prompt, *, system="", temperature=0.0):
        return dict(decision)
    return _llm_json


class AnchorExtractTest(unittest.TestCase):
    def test_01_extract_from_matched_result(self):
        anchor = scope_mod._anchor_from_result({
            "status": "matched",
            "selected": {
                "key_process": ANCHOR["key_process"],
                "source_id": ANCHOR["source_id"],
                "check_points": ANCHOR["check_points"],
            },
        })
        self.assertEqual(ANCHOR["key_process"], anchor["key_process"])
        self.assertEqual(ANCHOR["source_id"], anchor["source_id"])

    def test_02_ambiguous_or_failed_not_anchored(self):
        for bad in (
            {"status": "ambiguous", "selected": {"key_process": "x"}},
            {"status": "matched", "selected": {}},
            {"status": "matched"},
            None,
        ):
            self.assertIsNone(scope_mod._anchor_from_result(bad))

    def test_02b_extract_from_handler_wrapped_result(self):
        """线上真实结构：`_ok(reply, data=...)` 包一层，status/selected 在 data 下。

        2026-12-15 事故：测试只用扁平结构，7/7 全过但线上锚点永远提取不到。
        """
        inner = {
            "status": "matched",
            "selected": {
                "key_process": ANCHOR["key_process"],
                "source_id": ANCHOR["source_id"],
                "check_points": ANCHOR["check_points"],
            },
        }
        wrapped = {"ok": True, "reply": "已识别…", "data": inner,
                   "evidence": [], "cards": []}
        anchor = scope_mod._anchor_from_result(wrapped)
        self.assertIsNotNone(anchor)
        self.assertEqual(ANCHOR["key_process"], anchor["key_process"])
        self.assertEqual(ANCHOR["source_id"], anchor["source_id"])
        # 包装层里 status=ambiguous 时不落地
        wrapped_bad = {"ok": False, "data": {"status": "ambiguous", "selected": {}}}
        self.assertIsNone(scope_mod._anchor_from_result(wrapped_bad))

    def test_02c_ambiguous_wrapped_result_not_anchored(self):
        """生产事件 80383：包装 data.status=ambiguous、selected=null 不应落地。"""
        self.assertIsNone(scope_mod._anchor_from_result({
            "ok": False, "reply": "这次做的是哪个工序或部位？",
            "data": {"status": "ambiguous", "selected": None,
                     "query": "记录验收工作：混凝土浇筑，验收部位：房梁"},
        }))


class MultiTurnLockTest(unittest.TestCase):
    def _resolve(self, message, llm_decision, confirmed=None):
        with mock.patch.object(
            scope_mod.agent_llm_json, "llm_json", _fake_llm(llm_decision)
        ):
            return asyncio.run(scope_mod.resolve_acceptance_scope(
                message=message,
                project=SimpleNamespace(eng_type="市政"),
                confirmed=confirmed,
            ))

    def test_03_followup_location_only_locks_confirmed_process(self):
        """核心回归：次轮只说「房梁」，LLM 误选钢筋隐蔽 → 服务端锁回混凝土结构。"""
        result = self._resolve(
            "房梁",
            {"selected_index": 5, "confidence": 0.9,
             "key_process": "混凝土浇筑前的钢筋隐蔽验收", "reason": "房梁→梁→钢筋"},
            confirmed=ANCHOR,
        )
        selected = result.get("selected") or {}
        self.assertIn("混凝土结构", selected.get("key_process") or "")
        self.assertNotIn("钢筋隐蔽", selected.get("key_process") or "")
        self.assertEqual(ANCHOR["check_points"], selected.get("check_points"))

    def test_04_user_explicit_rechoose_is_respected(self):
        """用户明确改工序时不能锁——尊重改选。"""
        result = self._resolve(
            "不是混凝土浇筑，改成钢筋隐蔽验收",
            {"selected_index": 2, "confidence": 0.9,
             "key_process": "混凝土浇筑前的钢筋隐蔽验收"},
            confirmed=ANCHOR,
        )
        selected = result.get("selected") or {}
        self.assertIn("钢筋隐蔽", selected.get("key_process") or "")

    def test_05_no_anchor_keeps_llm_choice(self):
        """首轮无锚点：完全按 LLM 选，不乱锁。"""
        result = self._resolve(
            "房梁混凝土浇筑",
            {"selected_index": 3, "confidence": 0.8,
             "key_process": "混凝土浇筑前的钢筋隐蔽验收"},
            confirmed=None,
        )
        self.assertIsNotNone(result.get("selected"))

    def test_06_anchor_query_expands_search(self):
        """锚点工序名必须拼进检索 query——否则「房梁」候选池仍会漂。"""
        captured = {}
        real_search = scope_mod.search_acceptance_items

        def _spy(query, **kwargs):
            captured["query"] = query
            return real_search(query, **kwargs)

        with mock.patch.object(scope_mod, "search_acceptance_items", _spy), \
             mock.patch.object(scope_mod.agent_llm_json, "llm_json",
                               _fake_llm({"selected_index": 1, "confidence": 0.9})):
            asyncio.run(scope_mod.resolve_acceptance_scope(
                message="房梁", confirmed=ANCHOR,
            ))
        self.assertIn(ANCHOR["key_process"], captured.get("query", ""))
        self.assertIn("房梁", captured.get("query", ""))


class PrefetchTextTest(unittest.TestCase):
    def test_07_prefetch_text_carries_anchor_warning(self):
        from app.services import agent_acceptance_prefetch as pf

        with mock.patch.object(
            scope_mod.agent_llm_json, "llm_json",
            _fake_llm({"selected_index": 1, "confidence": 0.9}),
        ):
            text = asyncio.run(pf.prefetch_acceptance_evidence(
                message="房梁", confirmed=ANCHOR,
            ))
        self.assertIn("不得改选", text)
        self.assertIn(ANCHOR["key_process"], text)


class EventToLockChainTest(MultiTurnLockTest):
    """端到端：从生产真实事件流结构提取锚点 → 次轮锁定工序。

    复刻 2026-12-15 事故完整链路：
    首轮「混凝土浇筑」→ 系统问「部位是哪里」（matched 落库为 wrapper）；
    次轮「房梁」→ load_confirmed_anchor 必须提取到首轮工序并锁定。
    """

    def test_08_event_wrapper_to_anchor_to_lock(self):
        from types import SimpleNamespace
        from app.services import agent_session_events

        # 生产事件 80366 的真实 wrapper 结构（status/selected 在 data 下）
        first_round_result = {
            "ok": True, "reply": "已基于本地验收清单识别关键工序…",
            "data": {
                "ok": True, "status": "matched", "prefer_kind": "市政",
                "selected": {
                    "kind": "市政", "division": "主体结构",
                    "key_process": "混凝土结构（含脚手架、模板、钢筋、预应力）",
                    "source_id": "acceptance:市政:3:混凝土结构（含脚手架、模板、钢筋、预应力）",
                    "check_points": ANCHOR["check_points"],
                    "confidence": 0.72,
                },
            },
        }
        event = SimpleNamespace(
            type="tool/result",
            data_json={"tool": "resolve_acceptance_scope", "result": first_round_result},
        )

        async def fake_load_events(*a, **kw):
            return [event]

        with mock.patch.object(agent_session_events, "load_events", fake_load_events):
            anchor = asyncio.run(scope_mod.load_confirmed_anchor(
                db=object(), user_id=1, project_id=1, conversation_id="wx-test",
            ))
        self.assertIsNotNone(anchor, "首轮 wrapper 事件必须提取出锚点")
        self.assertIn("混凝土结构", anchor["key_process"])

        # 次轮只补「房梁」，LLM 误选钢筋隐蔽 → 应被锚点锁回
        result = self._resolve(
            "房梁",
            {"selected_index": 5, "confidence": 0.9,
             "key_process": "混凝土浇筑前的钢筋隐蔽验收", "reason": "房梁→梁→钢筋"},
            confirmed=anchor,
        )
        selected = result.get("selected") or {}
        self.assertIn("混凝土结构", selected.get("key_process") or "")
        self.assertNotIn("钢筋隐蔽", selected.get("key_process") or "")


class SuggestedAcceptanceTypeTest(MultiTurnLockTest):
    """2026-12-15：验收类型按清单建议类型带出（不再统一硬编码隐藏工程）。"""

    def test_01_mapping_table(self):
        """映射表：质量验收→检验批、材料进场验收→进场验收、隐蔽验收→隐蔽工程。"""
        self.assertEqual(scope_mod.suggested_acceptance_type("市政", "3"), "检验批")     # 质量验收→检验批
        self.assertEqual(scope_mod.suggested_acceptance_type("房建", "21"), "隐蔽工程")  # 隐蔽验收→隐蔽工程
        self.assertEqual(scope_mod.suggested_acceptance_type("房建", "26"), "进场验收")  # 材料进场验收→进场验收
        self.assertEqual(scope_mod.suggested_acceptance_type("房建", "999"), "")
        self.assertEqual(len(scope_mod._SUGGESTED_TYPES), 320)

    def test_02_service_overrides_llm_hardcoded_type(self):
        """LLM 硬编码隐藏工程 → 服务端用清单建议类型(检验批)覆盖。"""
        # 首轮：混凝土浇筑 matched 到市政3（混凝土结构），LLM 仍硬编码隐蔽工程
        result = self._resolve(
            "混凝土浇筑",
            {"selected_index": 1, "confidence": 0.9,
             "key_process": "混凝土结构（含脚手架、模板、钢筋、预应力）",
             "acceptance_type": "隐蔽工程"},
        )
        selected = result.get("selected") or {}
        self.assertEqual(selected.get("acceptance_type"), "检验批")

    def test_03_followup_locked_keeps_suggested_type(self):
        """多轮锁定工序时验收类型同样取锚条目的建议类型。"""
        result = self._resolve(
            "房梁",
            {"selected_index": 3, "confidence": 0.9,
             "key_process": "混凝土浇筑前的钢筋隐蔽验收",
             "acceptance_type": "隐蔽工程"},
            confirmed=ANCHOR,
        )
        selected = result.get("selected") or {}
        self.assertIn("混凝土结构", selected.get("key_process") or "")
        self.assertEqual(selected.get("acceptance_type"), "检验批")


if __name__ == "__main__":
    unittest.main()
