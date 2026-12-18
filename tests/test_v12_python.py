import os
import tempfile
import unittest
import zipfile

from jlc_preflight.checker import run_check
from jlc_preflight.drill import (aggregate_drill_chart, measure_points,
                                  mirror_point, parse_drill)


class V12PythonHelpersTest(unittest.TestCase):
    def test_drill_chart_aggregates_pth_npth_and_slots(self):
        pth = parse_drill("board-PTH.drl", """M48
METRIC,TZ,000.000
T1C0.300
%
T1
X1Y1
M30
""")
        npth = parse_drill("board-NPTH.drl", """M48
METRIC,TZ,000.000
T1C0.300
%
T1
X2Y2G85X3Y3
M30
""")
        rows = aggregate_drill_chart([pth, npth])
        self.assertEqual({r["type"] for r in rows}, {"金属化", "槽孔"})
        self.assertEqual(sum(r["count"] for r in rows), 2)

    def test_measure_and_bottom_mirror_math(self):
        m = measure_points((1, 2), (4, 6))
        self.assertAlmostEqual(m["dx_mm"], 3)
        self.assertAlmostEqual(m["dy_mm"], 4)
        self.assertAlmostEqual(m["distance_mm"], 5)
        self.assertAlmostEqual(m["distance_mil"], 196.8503937, places=5)
        self.assertEqual(mirror_point((2, 3), 10), (8, 3))

    def test_layer_role_override_changes_detected_layer(self):
        gerber = ("%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.2*%\n"
                  "D10*\nX000000Y000000D02*\nX010000Y000000D01*\nM02*\n").encode()
        drill = b"M48\nMETRIC,TZ,000.000\nT1C0.300\n%\nT1\nX1Y1\nM30\n"
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "board.zip")
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr("mystery.gbr", gerber)
                zf.writestr("board.GKO", gerber)
                zf.writestr("board.DRL", drill)
            report = run_check(path, layer_roles={"mystery.gbr": "顶层铜"})
            self.assertIn("mystery.gbr", report.layers["顶层铜箔"])


if __name__ == "__main__":
    unittest.main()
