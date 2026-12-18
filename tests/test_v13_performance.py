"""Regression coverage for the v1.4 geometry-check performance budget."""

import time
import unittest

from jlc_preflight.assembly import dfa_checks
from jlc_preflight.drc import run_drc
from jlc_preflight.drill import DrillInfo
from jlc_preflight.gerber import (
    GerberInfo,
    TOP_CU,
    BOT_CU,
    TOP_MASK,
    BOT_MASK,
    TOP_PASTE,
    BOT_PASTE,
)


def _dense_board():
    """Build a deterministic, parser-independent dense two-layer board.

    The geometry counts mirror a large real-world export while keeping this
    test independent of fixture files.  The check is expected to complete in
    less than 15 seconds on the supported Python CLI.
    """
    copper_top = []
    copper_bottom = []
    for i in range(10_000):
        x = (i % 400) * 0.16
        y = (i // 400) * 0.55
        copper_top.append(("seg", x, y, x + 0.10, y, 0.05))
        copper_bottom.append(("seg", x + 0.03, y + 0.08,
                              x + 0.13, y + 0.08, 0.05))

    mask_top, mask_bottom = [], []
    paste_top, paste_bottom = [], []
    for i in range(2_500):
        x = (i % 100) * 0.65
        y = (i // 100) * 0.55
        mask_top.append(("flash", x, y, 0.30, 0.30, "C"))
        mask_bottom.append(("flash", x + 0.15, y + 0.15, 0.30, 0.30, "C"))
        paste_top.append(("flash", x, y, 0.20, 0.20, "C"))
        paste_bottom.append(("flash", x + 0.15, y + 0.15, 0.20, 0.20, "C"))

    gerbers = [
        GerberInfo("fcu.gtl", layer=TOP_CU, geometry=copper_top),
        GerberInfo("bcu.gbl", layer=BOT_CU, geometry=copper_bottom),
        GerberInfo("fmask.gts", layer=TOP_MASK, geometry=mask_top),
        GerberInfo("bmask.gbs", layer=BOT_MASK, geometry=mask_bottom),
        GerberInfo("fpaste.gtp", layer=TOP_PASTE, geometry=paste_top),
        GerberInfo("bpaste.gbp", layer=BOT_PASTE, geometry=paste_bottom),
    ]
    holes = [(i % 100 * 0.65 + 0.32, i // 100 * 0.55 + 0.32, 0.20)
             for i in range(2_000)]
    drills = DrillInfo("PTH.drl", tools={1: 0.20}, used_tools={1: len(holes)},
                       holes=holes, hole_count=len(holes))
    placements = [{"designator": f"R{i + 1}", "footprint": "0603",
                   "x": (i % 25) * 2.5, "y": (i // 25) * 2.5,
                   "layer": "Top"} for i in range(500)]
    return gerbers, drills, placements


class V13PerformanceTest(unittest.TestCase):
    def test_dense_board_completes_within_budget(self):
        gerbers, drills, placements = _dense_board()
        started = time.perf_counter()
        metrics = run_drc(gerbers, drills, layer_count=2)
        dfa_checks(placements, smt_parts=len(placements))
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 15.0, f"dense geometry check took {elapsed:.2f}s")
        self.assertIn("candidate_pair_cap", metrics)
        self.assertIn("sampled", metrics)


if __name__ == "__main__":
    unittest.main()
