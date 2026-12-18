import os
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile

from examples import make_sample
from jlc_preflight import gerber as G
from jlc_preflight.drc import run_drc
from jlc_preflight.diff import diff_archives, render_diff_text
from jlc_preflight.checker import run_check
from jlc_preflight.drill import DrillInfo, parse_drill
from jlc_preflight.gerber import GerberInfo, TOP_CU
from jlc_preflight.impedance import calculate, recommend_width
from jlc_preflight.assembly import orientation_recommendation
from jlc_preflight.panel import panelize_zip


class TestV11Features(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required for JS DRC parity")
    def test_python_js_drc_parity_on_sample_geometry(self):
        """Run web/drc.js on the exact geometry parsed by the Python DRC."""
        script = (
            'const d=require("./web/drc.js");'
            'let s="";process.stdin.on("data",x=>s+=x).on("end",()=>'
            'process.stdout.write(JSON.stringify(d.runDrc(JSON.parse(s),[],2))));'
        )
        with tempfile.TemporaryDirectory() as td:
            paths = make_sample.build(td)
            for name, expected_spacing in (("sample_good", 0.175),
                                           ("sample_broken", 0.05)):
                with zipfile.ZipFile(paths[name]) as archive:
                    gerbers = []
                    payload = []
                    for member in archive.namelist():
                        if not (member.endswith(".GTL") or member.endswith(".GBL")):
                            continue
                        info = G.parse_gerber(member,
                                              archive.read(member).decode("ascii"))
                        gerbers.append(info)
                        payload.append({"layer": info.layer,
                                        "geometry": info.geometry})
                py = run_drc(gerbers, layer_count=2)
                proc = subprocess.run(
                    ["node", "-e", script], input=json.dumps(payload),
                    text=True, capture_output=True, check=True)
                js = json.loads(proc.stdout)
                self.assertAlmostEqual(py["spacing_min_mm"], expected_spacing,
                                       places=4)
                self.assertAlmostEqual(js["spacing_min_mm"],
                                       py["spacing_min_mm"], places=4)
                self.assertEqual(len(js["spacing_violations"]),
                                 len(py["spacing_violations"]))

    def test_spacing_and_annular_ring(self):
        g = GerberInfo("top.gtl", layer=TOP_CU, geometry=[
            ("seg", 0, 0, 2, 0, 0.1),
            ("seg", 0, 0.25, 2, 0.25, 0.1),
            ("flash", 5, 5, 0.20, 0.20, "C"),
        ])
        d = DrillInfo("holes.drl", holes=[(5, 5, 0.15)])
        result = run_drc([g], d, 2)
        self.assertAlmostEqual(result["spacing_min_mm"], 0.15, places=3)
        self.assertEqual(len(result["spacing_violations"]), 0)
        self.assertAlmostEqual(result["annular_ring_min_mm"], 0.025, places=3)
        self.assertTrue(result["annular_ring_violations"])

    def test_impedance_reference(self):
        result = calculate(0.2, 0.2, "4layer_1.6mm")
        self.assertAlmostEqual(result["impedance_ohms"], 50.0, delta=2.5)
        rec = recommend_width(100, "4layer_1.6mm", differential=True, spacing_mm=0.2)
        self.assertAlmostEqual(rec["impedance_ohms"], 100.0, delta=1.0)

    def test_orientation_table_match(self):
        suggestion = orientation_recommendation("U1", "SOT-23-5", "LDO", 0)
        self.assertIsNotNone(suggestion)
        self.assertEqual(suggestion["suggested_angle"], 180.0)
        self.assertEqual(suggestion["confidence"], "medium")

    def test_panel_rails_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            paths = make_sample.build(td)
            out = os.path.join(td, "panel.zip")
            result = panelize_zip(paths["sample_good"], out, 2, 2,
                                  rails=True, tool_holes=True,
                                  fiducials=True, tab_width_mm=0.8)
            self.assertEqual((result.width_mm, result.height_mm), (112.0, 92.0))
            with zipfile.ZipFile(out) as zf:
                self.assertTrue(any(n.endswith(".gto") for n in zf.namelist()))
                drill_name = next(n for n in zf.namelist() if n.endswith(".drl"))
                drill = parse_drill(drill_name, zf.read(drill_name).decode("ascii"))
            self.assertEqual(drill.hole_count, result.drill_holes)
            self.assertEqual(result.tool_holes, 4)
            self.assertEqual(result.fiducials, 4)

    def test_diff_detects_bom_cpl_and_size(self):
        with tempfile.TemporaryDirectory() as td:
            def write(path, size, bom, cpl):
                gerber = ("%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.1*%\n"
                          "D10*\nX000000Y000000D02*\n"
                          f"X{int(size * 1_000_000):010d}Y{int(40 * 1_000_000):010d}D01*\nM02*\n").encode()
                drill = b"M48\nMETRIC,TZ,000.000\nT1C0.300\n%\nT1\nX1Y1\nM30\n"
                with zipfile.ZipFile(path, "w") as zf:
                    zf.writestr("top.GTL", gerber)
                    zf.writestr("board.GKO", gerber)
                    zf.writestr("board.DRL", drill)
                    zf.writestr("bom.csv", bom)
                    zf.writestr("cpl.csv", cpl)
            bom_old = b"Designator,Quantity,Value,Footprint,LCSC Part #\nR1,1,10k,R0603,C1\nR2,1,1k,R0603,C2\n"
            bom_new = b"Designator,Quantity,Value,Footprint,LCSC Part #\nR1,1,20k,R0603,C1\n"
            cpl = b"Designator,Mid X,Mid Y,Layer,Rotation\nR1,1,1,Top,0\nR2,2,2,Top,0\n"
            old, new = os.path.join(td, "old.zip"), os.path.join(td, "new.zip")
            write(old, 50, bom_old, cpl)
            write(new, 52, bom_new, cpl)
            result = diff_archives(old, new)
            self.assertTrue(result["board_size"]["changed"])
            self.assertIn("R2", result["bom"]["removed"])
            self.assertEqual(result["bom"]["value_changes"][0]["designator"], "R1")

    def test_diff_zip_auto_includes_generic_bom_cpl_and_diameter_changes(self):
        """Generic archive member names still affect score and revision diff."""
        with tempfile.TemporaryDirectory() as td:
            paths = make_sample.build(td)
            archives = {}
            for name in ("sample_good", "sample_broken"):
                out = os.path.join(td, name + "_with_assembly.zip")
                with zipfile.ZipFile(paths[name]) as src, zipfile.ZipFile(out, "w") as dst:
                    for item in src.infolist():
                        dst.writestr(item, src.read(item))
                    dst.write(paths[name + "_bom"], "components.csv")
                    dst.write(paths[name + "_cpl"], "positions.csv")
                archives[name] = out
            old = run_check(archives["sample_good"])
            new = run_check(archives["sample_broken"])
            result = diff_archives(archives["sample_good"], archives["sample_broken"])
            self.assertEqual((old.score, new.score), (100, 25))
            self.assertEqual(result["score"]["new"], new.score)
            self.assertTrue(result["drill"]["diameters_changed"])
            self.assertFalse(result["drill"]["count_changed"])
            text = render_diff_text(result)
            self.assertIn("钻孔数量：58 → 58 个", text)
            self.assertIn("孔径分布", text)


if __name__ == "__main__":
    unittest.main()
