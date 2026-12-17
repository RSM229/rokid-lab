"""签认链单元测试（2026-12-14 双空间改造）。

不依赖 app.main，避免 prometheus_client 等运行时依赖缺失导致收集失败。
"""
import unittest

from app.services.document_signoffs import (
    CHAIN_ORDER,
    node_satisfied,
    signoff_chain_nodes,
)


class _Doc:
    def __init__(self, doc_type: str, form_code: str | None = None):
        self.doc_type = doc_type
        self.form_code = form_code


class SignoffChainTest(unittest.TestCase):
    def test_chain_order_matches_regulation(self):
        self.assertEqual(
            list(CHAIN_ORDER),
            ["inspector", "acceptor", "reviewer", "supervisor", "chief", "project_seal"],
        )

    def test_inspector_only_documents(self):
        """旁站/见证/监理日志：实施人本人签即可。"""
        for doc in (
            _Doc("旁站记录"),
            _Doc("巡视记录"),
            _Doc("见证取样记录", "witness_record"),
            _Doc("监理日志", "gd_b_220_rizhi"),
        ):
            self.assertEqual(signoff_chain_nodes(doc), [["inspector"]], doc.doc_type)

    def test_acceptance_uses_acceptor(self):
        self.assertEqual(signoff_chain_nodes(_Doc("验收记录")), [["acceptor"]])

    def test_monthly_report_chief_then_seal(self):
        """月报：总监签发 → 项目章，串行两节点。"""
        self.assertEqual(
            signoff_chain_nodes(_Doc("监理月报", "gd_b_221_yuebao")),
            [["chief"], ["project_seal"]],
        )

    def test_notice_supervisor_or_chief_then_seal(self):
        """通知单：专监/总监任选一人 → 项目章。"""
        self.assertEqual(
            signoff_chain_nodes(_Doc("监理工程师通知单（质量类）", "gd_b_215_tongzhi")),
            [["supervisor", "chief"], ["project_seal"]],
        )

    def test_no_required_slots_means_no_chain(self):
        """无必签项的历史文书（如日记）：空链，由调用方直接归档。"""
        self.assertEqual(signoff_chain_nodes(_Doc("监理日记", "jianli_riji")), [])

    def test_any_of_group_satisfied_by_one_signature(self):
        self.assertTrue(node_satisfied(["supervisor", "chief"], {"chief"}))
        self.assertTrue(node_satisfied(["supervisor", "chief"], {"supervisor"}))
        self.assertFalse(node_satisfied(["supervisor", "chief"], {"inspector"}))

    def test_serial_node_not_satisfied_by_wrong_slot(self):
        self.assertFalse(node_satisfied(["chief"], {"supervisor"}))
        self.assertTrue(node_satisfied(["chief"], {"chief"}))


if __name__ == "__main__":
    unittest.main()


class FreeSignoffTest(unittest.TestCase):
    """自由签名：岗位不符软提示，硬约束仍挡住。"""

    def test_slot_advice_for_chief_signed_by_inspector(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        from app.services.document_signoffs import assert_slot_signable

        doc = _Doc("监理日志", "gd_b_220_rizhi")  # 有 inspector/supervisor/chief 三槽位
        doc.project_id = 1
        user = MagicMock()
        user.id = 1
        user.has_permission = MagicMock(return_value=False)

        # 模拟：项目成员存在，岗位 inspector，签 chief
        member = MagicMock()
        member.role = "inspector"
        member.extra_roles = None

        async def run():
            db = MagicMock()
            result = MagicMock()
            result.scalar_one_or_none.return_value = member
            db.execute = AsyncMock(return_value=result)
            advice = await assert_slot_signable(db, doc, user, "chief")
            self.assertIsNotNone(advice)
            self.assertIn("总监", advice)

        asyncio.run(run())
