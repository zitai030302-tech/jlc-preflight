import io
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))

from jlc_preflight import gerber as G
from jlc_preflight.checker import detect_silkscreen_over_pad, run_check
from jlc_preflight.cli import main as cli_main
from jlc_preflight.drill import parse_drill
from jlc_preflight.panel import panelize
import make_sample


def _reparse(data: bytes):
    gerbers, drills = [], []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
        for name in names:
            text = zf.read(name).decode("utf-8", "replace")
            if name.lower().endswith((".drl", ".xln", ".txt")) and "M48" in text[:200]:
                drills.append(parse_drill(name, text))
            elif name.lower().endswith((".gbr", ".gtl", ".gbl", ".gko", ".gto", ".gbo", ".gts", ".gbs", ".gtp", ".gbp")):
                gerbers.append(G.parse_gerber(name, text))
    return names, gerbers, drills


class TestPanelize(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.paths = make_sample.build(cls.tmp)
        cls.good = cls.paths["sample_good"]

    def test_mousebite_2x2_roundtrip(self):
        result = panelize(self.good, 2, 2, 2.0, "mousebite")
        # sample board is 50x40mm; panel = 2*50+2 gap, 2*40+2 gap
        self.assertAlmostEqual(result.width_mm, 102.0, places=1)
        self.assertAlmostEqual(result.height_mm, 82.0, places=1)
        names, gerbers, drills = _reparse(result.data)
        self.assertTrue(any("outline" in n.lower() or n.lower().endswith(".gko")
                            for n in names))
        outline = [g for g in gerbers if g.layer == G.OUTLINE]
        self.assertTrue(outline)
        self.assertAlmostEqual(outline[0].width_mm, 102.0, delta=0.6)
        self.assertAlmostEqual(outline[0].height_mm, 82.0, delta=0.6)
        holes = sum(d.hole_count for d in drills)
        self.assertEqual(holes, result.drill_holes)
        # original holes x4 boards + mouse-bite holes
        single = panelize(self.good, 1, 1, 2.0, "mousebite")
        self.assertGreater(holes, single.drill_holes * 4)
        self.assertTrue(any("免费打样" in w or "拼板费" in w
                            for w in result.warnings))

    def test_vcut_1x3_roundtrip(self):
        result = panelize(self.good, 1, 3, 2.0, "vcut")
        self.assertAlmostEqual(result.width_mm, 50.0, places=1)
        self.assertAlmostEqual(result.height_mm, 124.0, places=1)
        names, gerbers, drills = _reparse(result.data)
        self.assertTrue(gerbers)
        single = panelize(self.good, 1, 1, 2.0, "vcut")
        self.assertEqual(result.drill_holes, single.drill_holes * 3)

    def test_cli_panel_smoke(self):
        out = os.path.join(self.tmp, "panel.zip")
        rc = cli_main(["panel", self.good, "--panel", "2x2",
                       "--panel-style", "mousebite", "-o", out])
        self.assertEqual(rc, 0)
        self.assertTrue(zipfile.is_zipfile(out))


class TestSilkscreenOverPad(unittest.TestCase):
    def _gerber(self, name, layer_ff, body):
        text = (f"%TF.FileFunction,{layer_ff}*%\n%FSLAX46Y46*%\n%MOMM*%\n"
                f"%ADD10C,0.150*%\n%ADD11R,1.000X0.600*%\n{body}\nM02*\n")
        return G.parse_gerber(name, text)

    def test_overlap_flagged(self):
        cu = self._gerber("a.GTL", "Copper,L1,Top",
                          "D11*\nX010000000Y010000000D03*")
        silk = self._gerber("a.GTO", "Legend,Top",
                            "D10*\nX005000000Y010000000D02*\n"
                            "X015000000Y010000000D01*")
        result = detect_silkscreen_over_pad([cu, silk])
        self.assertGreaterEqual(result["count"], 1)

    def test_clear_silkscreen_not_flagged(self):
        cu = self._gerber("a.GTL", "Copper,L1,Top",
                          "D11*\nX010000000Y010000000D03*")
        silk = self._gerber("a.GTO", "Legend,Top",
                            "D10*\nX005000000Y020000000D02*\n"
                            "X015000000Y020000000D01*")
        result = detect_silkscreen_over_pad([cu, silk])
        self.assertEqual(result["count"], 0)

    def test_good_sample_no_silkscreen_warning(self):
        tmp = tempfile.mkdtemp()
        paths = make_sample.build(tmp)
        report = run_check(paths["sample_good"],
                           bom_path=paths["sample_good_bom"],
                           cpl_path=paths["sample_good_cpl"])
        self.assertEqual(report.score, 100)
        self.assertEqual(report.silkscreen_over_pad.get("count", 0), 0)


if __name__ == "__main__":
    unittest.main()
