import unittest

from jlc_preflight.assembly import dfa_checks, quote_facts
from jlc_preflight.drc import run_drc
from jlc_preflight.drill import DrillInfo
from jlc_preflight.gerber import GerberInfo, TOP_MASK, TOP_PASTE, TOP_CU


class V13DfaDfmTest(unittest.TestCase):
    def test_mask_sliver_and_via_in_pad(self):
        mask = GerberInfo(
            "fmask.gts", layer=TOP_MASK,
            geometry=[
                ("flash", 0.0, 0.0, 1.0, 1.0, "C"),
                ("flash", 1.04, 0.0, 1.0, 1.0, "C"),
            ],
        )
        paste = GerberInfo(
            "fpaste.gtp", layer=TOP_PASTE,
            geometry=[("flash", 5.0, 5.0, 1.0, 1.0, "C")],
        )
        mask_pad = GerberInfo(
            "fmask2.gts", layer=TOP_MASK,
            geometry=[("flash", 5.0, 5.0, 2.0, 2.0, "C")],
        )
        drill = DrillInfo(
            "PTH.drl", tools={1: 0.3}, used_tools={1: 1},
            holes=[(5.0, 5.0, 0.3)], hole_count=1,
        )
        metrics = run_drc([mask, paste, mask_pad], drill)
        self.assertTrue(metrics["mask_sliver_violations"])
        self.assertEqual(metrics["via_in_pad_count"], 1)

    def test_profile_switching_changes_spacing_verdict(self):
        copper = GerberInfo(
            "fcu.gtl", layer=TOP_CU,
            geometry=[
                ("seg", 0.0, 0.0, 1.0, 0.0, 0.2),
                ("seg", 0.0, 0.31, 1.0, 0.31, 0.2),
            ],
        )
        jlc = run_drc([copper], profile={"name": "嘉立创", "spacing_mm": 0.1})
        strict = run_drc([copper], profile={"name": "自定义", "spacing_mm": 0.2})
        self.assertFalse(jlc["spacing_violations"])
        self.assertTrue(strict["spacing_violations"])

    def test_dfa_collision_cpl_overlap_and_tombstone(self):
        rows = [
            {"designator": "R1", "footprint": "0603", "x": 1, "y": 1,
             "layer": "Top", "pad_areas": [1.0, 0.5],
             "paste_areas": [1.0, 0.5]},
            {"designator": "R2", "footprint": "0603", "x": 1, "y": 1,
             "layer": "Top"},
        ]
        result = dfa_checks(rows)
        self.assertTrue(result["collisions"])
        self.assertTrue(result["cpl_overlaps"])
        self.assertTrue(result["tombstone"])

    def test_quote_facts_area_and_counts(self):
        facts = quote_facts(
            (50, 40), 2,
            {"holes": 3, "min_mm": 0.3},
            {"records": [
                {"type": "resistor", "footprint": "0603"},
                {"type": "header", "footprint": "PinHeader_1x02"},
            ]},
        )
        self.assertEqual(facts["area_cm2"], 20.0)
        self.assertEqual(facts["holes"], 3)
        self.assertEqual(facts["smd"], 1)
        self.assertEqual(facts["tht"], 1)
        self.assertEqual(facts["min_hole_mm"], 0.3)


if __name__ == "__main__":
    unittest.main()
