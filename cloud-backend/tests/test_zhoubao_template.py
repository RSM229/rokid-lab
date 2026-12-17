# -*- coding: utf-8 -*-
"""GD-B-223 监理周报自建版式渲染回归（2026-12-15）。

此前周报 template=None 走 _render_plain_docx 降级（标题+字段表），
生产 38 份周报全是降级产物。本次注册自建模板 22监理周报（自建版式）.docx
+ 专用填充器 fill_zhoubao，验证：
1. render_form 走模板路径（非降级）；
2. 封面值落对应格、正文七节标签后追加、不覆盖标签；
3. 正文含「日」字样不被签名日期回填误伤（市政监-24 教训）；
4. 签名区日期照填。
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from docx import Document as DocxDocument

# 🔴 环境隔离：settings 是 pydantic 单例，import 时固化 knowledge_base_path。
# 合跑时 tests.test_diary_generate 先 import 会把 KB 指向它的空沙盒——
# 之后改 os.environ 无效。解法：setUpClass 里直接改 settings 单例属性
# （render_form 每次读 settings.knowledge_base_path），测后还原。
_KB = Path(tempfile.mkdtemp(prefix="zhoubao_kb_"))
_SRC_TPL = (
    Path(__file__).resolve().parents[2] / "知识库" / "省统表word版" / "22监理周报（自建版式）.docx"
)
_TPL_DIR = _KB / "省统表word版"
_TPL_DIR.mkdir(parents=True, exist_ok=True)
shutil.copy(str(_SRC_TPL), str(_TPL_DIR / _SRC_TPL.name))

from app.services.form_renderer import render_form  # noqa: E402
from app.config import settings  # noqa: E402

_WORKDIR = tempfile.mkdtemp(prefix="zhoubao_tpl_")
# 封面键对齐 generate_aggregate_doc 的 content 键
DATA = {
    "project_name": "周报版式测试工程",
    "doc_number": "GD-B-223-0007",
    "period": "2026年12月8日—12月14日",
    "date": "2026-12-14",
    "construction_unit": "中铁十二局集团第三工程有限公司",
    "supervision_org": "广东工程建设监理有限公司",
    "supervisor": "陈宇文",
    "chief_supervisor": "陈宇文",
    "construction_progress": "本周完成底板混凝土浇筑，12月10日浇筑完成28日验收准备。",
    "material_section": "进场钢筋一批，见证取样送检合格。",
    "supervision_section": "旁站2次，巡视5次。",
    "parallel_section": "A区钢筋间距：实测符合，结论：合格。",
    "acceptance_section": "底板钢筋隐蔽验收1次，符合要求。",
    "problems_section": "无重大质量问题。",
    "other_work_section": "召开周例会1次。",
    "next_week_plan": "下周开展墙柱钢筋验收。",
}


class ZhoubaoTemplateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # settings 单例的 KB 可能已被先加载的测试模块固化指向其沙盒——
        # 本类渲染前切到自己的 KB 沙盒（含模板副本），测后由 tearDownClass 还原
        cls._orig_kb = settings.knowledge_base_path
        settings.knowledge_base_path = _KB
        cls.out = render_form("gd_b_223_zhoubao", dict(DATA), output_dir=Path(_WORKDIR))
        settings.knowledge_base_path = cls._orig_kb

    @classmethod
    def tearDownClass(cls):
        settings.knowledge_base_path = cls._orig_kb

    def test_01_rendered_via_template_not_plain_fallback(self):
        """走模板路径：产物含两个表格（封面表+正文七节表）。"""
        d = DocxDocument(str(self.out))
        self.assertEqual(2, len(d.tables))
        cover = d.tables[0]
        self.assertEqual("周报版式测试工程", cover.rows[0].cells[1].text.strip())
        self.assertEqual("GD-B-223-0007", cover.rows[0].cells[3].text.strip())

    def test_02_period_label_in_cover(self):
        d = DocxDocument(str(self.out))
        r1 = d.tables[0].rows[1].cells
        self.assertIn("12月8日", r1[3].text)
        self.assertIn("12月14日", r1[3].text)

    def test_03_sections_after_labels_and_labels_kept(self):
        d = DocxDocument(str(self.out))
        body = d.tables[1]
        texts = [row.cells[0].text for row in body.rows]
        # 标签保留且内容跟在标签后
        self.assertIn("一、本周施工进展情况：", texts[0])
        self.assertIn("底板混凝土浇筑", texts[0])
        self.assertIn("三、旁站、巡视、平行检验情况：", texts[2])
        self.assertIn("旁站2次", texts[2])
        self.assertIn("A区钢筋间距", texts[2])
        # 每节内容都落位
        self.assertIn("钢筋隐蔽验收", texts[3])
        self.assertIn("无重大质量问题", texts[4])
        self.assertIn("周例会", texts[5])

    def test_04_body_date_words_not_clobbered(self):
        """正文「28日」「12月10日」不得被签名日期回填误伤。"""
        d = DocxDocument(str(self.out))
        full = "\n".join(row.cells[0].text for row in d.tables[1].rows)
        self.assertIn("28日验收", full)
        self.assertIn("12月10日", full)
        # 签名区日期照填（submit/date → 2026年12月14日）
        sig_text = "\n".join(p.text for p in d.paragraphs)
        self.assertIn("2026年", sig_text)
        self.assertIn("12月", sig_text)
        self.assertIn("14日", sig_text)

    def test_05_signature_inline(self):
        d = DocxDocument(str(self.out))
        sig_text = "\n".join(p.text for p in d.paragraphs)
        self.assertIn("陈宇文", sig_text)


if __name__ == "__main__":
    unittest.main()
