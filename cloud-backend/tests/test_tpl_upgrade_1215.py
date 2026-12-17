# -*- coding: utf-8 -*-
"""2026-12-15 模板升级回归：照片区/表号覆盖/联系单专用填充器。"""
import unittest
from pathlib import Path

from app.config import settings

_KB = Path(__file__).resolve().parents[1] / "知识库"
_OUT = Path(__file__).resolve().parents[1] / "tmp_render_out"
settings.knowledge_base_path = _KB
settings.export_dir = _OUT
settings.upload_dir = _OUT / "uploads"
_OUT.mkdir(parents=True, exist_ok=True)
(_OUT / "uploads").mkdir(parents=True, exist_ok=True)

from docx import Document
from app.services.form_renderer import render_form, FILLERS


class TplUpgradeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PIL import Image
        cls.img1 = _OUT / "uploads" / "u1.jpg"
        cls.img2 = _OUT / "uploads" / "u2.jpg"
        Image.new("RGB", (320, 240), (180, 90, 40)).save(cls.img1)
        Image.new("RGB", (320, 240), (40, 90, 180)).save(cls.img2)

    def test_01_fillers_registered(self):
        self.assertIn("gd_b_216_lianxi", FILLERS)
        self.assertIn("gdaq_30307_lianxi", FILLERS)

    def test_02_tongzhi_form_number_override(self):
        out = render_form("gd_b_215_tongzhi", {"project_name": "p", "doc_number": "200",
            "to_unit": "u", "subject": "s", "problems": "q", "date": "2025-01-01",
            "supervisor": "x", "form_number": "GD-B1-210"})
        d = Document(str(out))
        tz = [p.text for p in d.paragraphs if "GD-B" in p.text]
        self.assertEqual(tz[0], "GD-B1-210 200")

    def test_03_tongzhi_old_path_keeps_template_number(self):
        out = render_form("gd_b_215_tongzhi", {"project_name": "p", "doc_number": "004",
            "to_unit": "u", "subject": "s", "problems": "q", "date": "2025-01-01", "supervisor": "x"})
        d = Document(str(out))
        tz = [p.text for p in d.paragraphs if "GD-B-215" in p.text]
        self.assertTrue(tz and tz[0].startswith("GD-B-215"), tz)

    def test_04_tongzhi_photos_grid(self):
        out = render_form("gd_b_215_tongzhi", {"project_name": "p", "doc_number": "1",
            "to_unit": "u", "subject": "s", "problems": "q", "date": "2025-01-01", "supervisor": "x",
            "attached_images": ["/uploads/u1.jpg", "/uploads/u2.jpg"]})
        d = Document(str(out))
        texts = [p.text for p in d.paragraphs]
        self.assertTrue(any("附现场问题照片" in t for t in texts))
        self.assertGreaterEqual(len(d.tables), 2)
        self.assertEqual(len(d.tables[1].rows), 1)  # 2图1行
        self.assertIn("图1", d.tables[1].rows[0].cells[0].text)
        self.assertIn("图2", d.tables[1].rows[0].cells[1].text)
        # 尾部不重复
        self.assertFalse(any("附：现场影像" in t for t in texts))

    def test_05_tongzhi_no_photo_removes_grid(self):
        out = render_form("gd_b_215_tongzhi", {"project_name": "p", "doc_number": "2",
            "to_unit": "u", "subject": "s", "problems": "q", "date": "2025-01-01", "supervisor": "x"})
        d = Document(str(out))
        texts = [p.text for p in d.paragraphs]
        self.assertFalse(any("附现场问题照片" in t for t in texts))

    def test_06_lianxi_dual_units(self):
        out = render_form("gd_b_216_lianxi", {"project_name": "p", "doc_number": "216",
            "to_units": ["广州建筑股份有限公司", "广州一建建设集团有限公司"],
            "subject": "关于渗水事宜", "content": "存在渗水问题", "date": "2022-08-11",
            "supervisor": "李四", "main_send": "两单位", "cc_unit": "建设中心", "form_number": "GD-B1-226"})
        d = Document(str(out))
        cell = d.tables[0].rows[0].cells[0]
        joined = chr(10).join(p.text for p in cell.paragraphs)
        self.assertIn("致：（主）广州建筑股份有限公司", joined)
        self.assertIn("（成）广州一建建设集团有限公司", joined)
        self.assertIn("主送：两单位", joined)
        self.assertIn("抄送：建设中心", joined)
        tz = [p.text for p in d.paragraphs if "GD-B" in p.text]
        self.assertEqual(tz[0], "GD-B1-226 216")

    def test_07_lianxi_single_unit(self):
        out = render_form("gd_b_216_lianxi", {"project_name": "p", "doc_number": "3",
            "to_unit": "某公司", "subject": "s", "content": "c", "date": "2026-01-01", "supervisor": "x"})
        d = Document(str(out))
        cell = d.tables[0].rows[0].cells[0]
        joined = chr(10).join(p.text for p in cell.paragraphs)
        self.assertIn("致：某公司", joined)
        self.assertNotIn("（主）", joined)

    def test_08_lianxi_photos(self):
        out = render_form("gd_b_216_lianxi", {"project_name": "p", "doc_number": "4",
            "to_unit": "u", "subject": "s", "content": "c", "date": "2026-01-01", "supervisor": "x",
            "attached_images": ["/uploads/u1.jpg", "/uploads/u2.jpg", "/uploads/u1.jpg"]})
        d = Document(str(out))
        texts = [p.text for p in d.paragraphs]
        self.assertTrue(any("附现场问题照片" in t for t in texts))
        self.assertGreaterEqual(len(d.tables), 2)
        # 去重后 2 图 = 1 行
        self.assertEqual(len(d.tables[1].rows), 1)


if __name__ == "__main__":
    unittest.main()
