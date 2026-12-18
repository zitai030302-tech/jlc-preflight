import time
import unittest

from jlc_preflight.drc import _Shape, _spacing_for_layer_details, run_drc
from jlc_preflight.gerber import GerberInfo, TOP_CU


class TestDrcSpacingGrid(unittest.TestCase):
    def test_parallel_traces_below_limit_are_reported(self):
        g = GerberInfo("top.gtl", layer=TOP_CU, geometry=[
            ("seg", 0, 0, 10, 0, 0.10),
            ("seg", 0, 0.18, 10, 0.18, 0.10),
        ])
        result = run_drc([g], layer_count=2)
        self.assertAlmostEqual(result["spacing_min_mm"], 0.08, places=4)
        self.assertEqual(result["spacing_status"], "warn")

    def test_connected_trace_chain_is_ignored(self):
        g = GerberInfo("top.gtl", layer=TOP_CU, geometry=[
            ("seg", 0, 0, 1, 0, 0.10),
            ("seg", 1, 0, 2, 0, 0.10),
        ])
        result = run_drc([g], layer_count=2)
        self.assertIsNone(result["spacing_min_mm"])
        self.assertEqual(result["spacing_status"], "advisory")

    def test_pad_and_escape_trace_are_ignored(self):
        g = GerberInfo("top.gtl", layer=TOP_CU, geometry=[
            ("flash", 0, 0, 0.30, 0.30, "C"),
            ("seg", 0.15, 0, 2, 0, 0.10),
        ])
        result = run_drc([g], layer_count=2)
        self.assertIsNone(result["spacing_min_mm"])
        self.assertFalse(result["spacing_violations"])

    def test_20000_shapes_complete_quickly(self):
        shapes = [_Shape("seg", (i * 2.0, 0, i * 2.0 + 0.4, 0, 0.10))
                  for i in range(20_000)]
        started = time.perf_counter()
        best, violations, sampled = _spacing_for_layer_details(shapes, 0.10)
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 2.0)
        self.assertIsNone(best)
        self.assertFalse(violations)
        self.assertFalse(sampled)


if __name__ == "__main__":
    unittest.main()
