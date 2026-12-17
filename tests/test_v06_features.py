import unittest

from jlc_preflight.assembly import (
    classify_footprint,
    component_statistics,
    estimate_price,
    parse_body_size,
)


class TestAssemblyClassifier(unittest.TestCase):
    def test_common_and_chinese_packages(self):
        self.assertEqual(classify_footprint("QFN-32_5x5", "STM32", "U1"), "qfn")
        self.assertEqual(classify_footprint("SOT-223", "AMS1117", "U2"), "sot")
        self.assertEqual(classify_footprint("LED_0603", "红色", "D1"), "led")
        self.assertEqual(classify_footprint("0603", "10k", "R1"), "resistor")
        self.assertEqual(classify_footprint("C0805", "100nF", "C1"), "capacitor")
        self.assertEqual(classify_footprint("电感 5x5", "4.7uH", "L1"), "inductor")

    def test_size_parser_uses_metric_dimensions(self):
        self.assertEqual(parse_body_size("R0603"), (1.6, 0.8))
        self.assertEqual(parse_body_size("QFN-32_5x5"), (5.0, 5.0))
        self.assertEqual(parse_body_size("QFN-48"), (7.0, 7.0))
        self.assertEqual(parse_body_size("SOT-223"), (6.5, 3.5))
        self.assertEqual(parse_body_size("USB-C-16P"), (9.0, 7.5))
        self.assertEqual(parse_body_size("SW_Push_6x6"), (6.0, 6.0))
        self.assertEqual(parse_body_size("Inductor_5x5"), (5.0, 5.0))
        self.assertEqual(parse_body_size("Crystal_SMD_5032"), (5.0, 3.2))
        self.assertEqual(parse_body_size("PinHeader_1x08_P2.54mm"), (20.32, 2.5))
        self.assertIsNone(parse_body_size("mystery-package"))

    def test_statistics_joins_bom_and_cpl(self):
        class Obj:
            components = [
                {"designator": "U1", "footprint": "QFN-32_5x5", "value": "MCU"},
                {"designator": "R1", "footprint": "0603", "value": "10k"},
            ]
            placements = [
                {"designator": "U1", "layer": "top"},
                {"designator": "R1", "layer": "bottom"},
            ]

        stats = component_statistics(Obj(), Obj())
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["placed"], 2)
        self.assertEqual(stats["bottom"], 1)
        self.assertEqual(stats["counts"]["qfn"], 1)
        self.assertEqual(stats["counts"]["resistor"], 1)


class TestPriceEstimate(unittest.TestCase):
    def test_small_and_large_boundaries_are_ranges(self):
        small = estimate_price((100, 100), 6, {"eligible": True})
        large = estimate_price((101, 100), 6, {"eligible": False})
        self.assertEqual(small["status"], "rough")
        self.assertIn("5片", small["scenarios"])
        self.assertIn("10片", small["scenarios"])
        self.assertEqual(small["scenarios"]["5片"]["pcb_range_yuan"], [20, 35])
        self.assertFalse(large["coupon_size_range"])
        self.assertGreaterEqual(large["scenarios"]["5片"]["pcb_range_yuan"][0], 20)
        self.assertIn("估算", small["disclaimer"])

    def test_missing_size_is_unknown_and_honest(self):
        result = estimate_price(None, None, {})
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["scenarios"], {})
        self.assertIn("SMT", result["smt_note"])


if __name__ == "__main__":
    unittest.main()
