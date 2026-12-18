import json
import os
import tempfile
import unittest
import zipfile

from jlc_preflight import load_profile
from jlc_preflight.checker import run_check


class V13ProfileTest(unittest.TestCase):
    def test_builtin_profiles_have_editable_limits(self):
        self.assertEqual(load_profile("jlc")["name"], "嘉立创")
        self.assertGreater(load_profile("pcbway")["edge_mm"], 0)

    def test_json_profile_round_trip(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump({"name": "自定义", "trace_mm": .3}, fh)
            name = fh.name
        try:
            p = load_profile(name)
            self.assertEqual(p["name"], "自定义")
            self.assertEqual(p["trace_mm"], .3)
        finally:
            os.unlink(name)

    def test_report_records_active_profile(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "board.zip")
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr("board.gtl", "%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.3*%\nD10*\nX0Y0D02*\nX100000Y0D01*\nM02*")
            report = run_check(path, profile="pcbway")
            self.assertEqual(report.profile["name"], "PCBWay")
            self.assertEqual(report.to_dict()["profile"]["name"], "PCBWay")


if __name__ == "__main__":
    unittest.main()
