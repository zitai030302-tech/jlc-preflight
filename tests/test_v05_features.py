import io
import os
import tempfile
import unittest
import zipfile

from jlc_preflight.bomcpl import parse_bom, parse_cpl
from jlc_preflight.checker import Report, _check_cpl, run_check, write_order_package


class TestV05BomCplGuidance(unittest.TestCase):
    def test_missing_lcsc_has_reference_search_link(self):
        info = parse_bom("bom.csv", b"Designator,Comment,Footprint\nR1,10k,0603\n")
        self.assertEqual(info.missing_lcsc_links[0]["keyword"], "10k 0603")
        self.assertIn("so.szlcsc.com/global.html?k=10k%200603", info.missing_lcsc_links[0]["url"])

    def test_cpl_outside_outline_is_warned(self):
        cpl = parse_cpl("cpl.csv", b"Designator,Mid X,Mid Y,Layer,Rotation\nU1,12,5,Top,0\n")
        report = Report(source="x.zip", cpl=cpl, board_bbox_mm=(0, 0, 10, 10))
        _check_cpl(report)
        self.assertEqual(cpl.outside_board, 1)
        self.assertTrue(any("板框外" in f.title for f in report.findings))


class TestV05OrderPackage(unittest.TestCase):
    def test_pack_contains_original_gerber_bom_cpl_and_note(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "board.zip")
            with zipfile.ZipFile(src, "w") as zf:
                zf.writestr("board.GKO", b"%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.2*%\nD10*\nX0000000000Y0000000000D02*\nX0010000000Y0010000000D01*\nM02*\n")
            bom = os.path.join(td, "bom.csv")
            cpl = os.path.join(td, "cpl.csv")
            open(bom, "wb").write(b"Designator,Comment\nR1,10k\n")
            open(cpl, "wb").write(b"Designator,Mid X,Mid Y\nR1,1,1\n")
            report = run_check(src, bom_path=bom, cpl_path=cpl)
            out = os.path.join(td, "order", "order.zip")
            write_order_package(out, src, report, bom, cpl)
            with zipfile.ZipFile(out) as zf:
                self.assertEqual(set(zf.namelist()), {
                    "Gerber_原始下单包.zip", "BOM_物料清单.csv", "CPL_坐标文件.csv", "下单说明.txt"})
                self.assertEqual(zf.read("BOM_物料清单.csv"), open(bom, "rb").read())
                self.assertIn("评分：", zf.read("下单说明.txt").decode())


if __name__ == "__main__":
    unittest.main()
