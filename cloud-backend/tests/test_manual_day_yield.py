# -*- coding: utf-8 -*-
"""手动 day 聚合与夜间队列的关系契约（2026-12-15 修同日双份日志）。

场景：夜间队列为某项目某日出过 run（成功/跳过/排队中），用户再点手动
「生成日志」（/aggregate period=day force=True）——旧逻辑只对 success 让路，
skipped/no_diaries 时会走记录聚合路径再建一份 doc，与队列版口径不同、
标题相同，用户看到两份当天日志。

修复契约：
1. run=success → 让路返回队列版 doc 信息（原有行为保持）；
2. run=skipped → 返回说明（无个人日记），不再建档；
3. run=queued/running → 返回「正在生成中」；
4. 无 run（夜间队列从未覆盖，如手动日当天还没到 00:10）→ 正常生成；
5. llm_polish 白名单含 next_week_plan（周报第七节内容源）。
"""
import asyncio
from types import SimpleNamespace

from app.services import period_report_service


def _make_run(status, doc_id=None, last_error=None):
    return SimpleNamespace(
        id=91, status=status, doc_id=doc_id, last_error=last_error,
    )


def _fake_db_with_run(run):
    """run=None 时 query 返回 None（无队列记录）。"""
    class FakeDb:
        async def execute(self, _stmt):
            row = run
            return SimpleNamespace(
                scalar_one_or_none=lambda: row,
            )

        async def get(self, model, _id):
            if model.__name__ == "Document" and run is not None and run.doc_id:
                return SimpleNamespace(
                    id=run.doc_id,
                    doc_number="GD-JL-15-20261214",
                    pdf_path="/exports/x.pdf",
                    docx_path="/exports/x.docx",
                    markdown_path="/exports/x.md",
                    content={"doc_number": "GD-JL-15-20261214"},
                    status="draft",
                )
            return None

    return FakeDb()


async def _call(run):
    db = _fake_db_with_run(run)
    return await period_report_service.generate_supervision_log(
        db, 15, __import__("datetime").date(2026, 12, 14),
        supervisor=SimpleNamespace(id=4, real_name="陈"),
        force=True,  # 🔴 手动接口就是 force=True——旧 bug 的触发条件
    )


def test_01_manual_yields_when_queue_run_success(monkeypatch):
    """队列已成功：手动让路，返回队列版 doc 信息。"""
    # 阻断进入生成路径（若未让路会抛错暴露）
    async def _boom(*_a, **_k):
        raise AssertionError("should yield, not generate")

    monkeypatch.setattr(period_report_service, "aggregate_records", _boom)
    result = asyncio.run(_call(_make_run("success", doc_id=581)))
    assert result["skipped"] is True
    assert result["doc_id"] == 581
    assert "夜间队列生成" in result["summary"]["reason"]


def test_02_manual_skips_when_queue_run_skipped_no_diaries(monkeypatch):
    """🔴 修复主断言：run=skipped/no_diaries 时手动不再建档。"""
    async def _boom(*_a, **_k):
        raise AssertionError("should skip, not aggregate")

    monkeypatch.setattr(period_report_service, "aggregate_records", _boom)
    result = asyncio.run(_call(_make_run("skipped", last_error="no_diaries")))
    assert result["skipped"] is True
    assert result["doc_id"] is None
    assert "无个人日记" in result["summary"]["reason"]


def test_03_manual_defers_when_queue_run_queued(monkeypatch):
    """run 仍在队列：返回生成中提示。"""
    async def _boom(*_a, **_k):
        raise AssertionError("should defer, not generate")

    monkeypatch.setattr(period_report_service, "aggregate_records", _boom)
    result = asyncio.run(_call(_make_run("queued")))
    assert result["skipped"] is True
    assert "正在队列生成" in result["summary"]["reason"]


def test_04_llm_polish_whitelist_has_next_week_plan():
    """周报第七节内容源：白名单已含 next_week_plan。"""
    import inspect
    src = inspect.getsource(period_report_service.llm_polish)
    assert "next_week_plan" in src, "llm_polish 白名单/提示词缺 next_week_plan"


if __name__ == "__main__":
    import types

    class _MP:  # 直跑时无需真 monkeypatch，直接改模块属性
        def __init__(self):
            self._undo = []

        def setattr(self, obj, name, value):
            self._undo.append((obj, name, getattr(obj, name)))
            setattr(obj, name, value)

    mp = _MP()
    test_01_manual_yields_when_queue_run_success(mp)
    mp = _MP()
    test_02_manual_skips_when_queue_run_skipped_no_diaries(mp)
    mp = _MP()
    test_03_manual_defers_when_queue_run_queued(mp)
    test_04_llm_polish_whitelist_has_next_week_plan()
    print("ALL PASS")
