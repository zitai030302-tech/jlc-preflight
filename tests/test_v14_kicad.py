import os
import tempfile
import unittest

from jlc_preflight import export_altium_summary, export_kicad_dru, load_kicad, parse_kicad_pcb
from jlc_preflight.checker import run_check


class V14KiCadTest(unittest.TestCase):
    def test_subset_primitives(self):
        with open(os.path.join(os.path.dirname(__file__), "sample_minimal.kicad_pcb"), encoding="utf-8") as fh:
            board = parse_kicad_pcb(fh.read())
        self.assertEqual(board["bbox"], (0.0, 0.0, 20.0, 10.0))
        self.assertEqual(len(board["outline"]), 1)
        self.assertEqual(len(board["footprints"]), 1)
        self.assertEqual(len(board["segments"]), 1)
        self.assertEqual(len(board["vias"]), 1)
        self.assertEqual(len(board["zones"]), 1)

    def test_check_direct_source(self):
        path = os.path.join(os.path.dirname(__file__), "sample_minimal.kicad_pcb")
        report = run_check(path)
        self.assertEqual(report.board_size_mm, (20.0, 10.0))
        self.assertTrue(any("近似导入" in f.title for f in report.findings))

    def test_rule_exports(self):
        dru = export_kicad_dru()
        self.assertIn("track_width", dru)
        self.assertIn("clearance", dru)
        self.assertIn("hole", dru)
        self.assertIn("edge_clearance", dru)
        self.assertIn("silk_clearance", dru)
        self.assertIn("最小线宽", export_altium_summary())


if __name__ == "__main__":
    unittest.main()
