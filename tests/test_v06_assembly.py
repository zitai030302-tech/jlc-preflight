import unittest

from jlc_preflight.assembly import (classify_footprint, component_statistics,
                                    estimate_price, parse_body_size)
from jlc_preflight.bomcpl import parse_bom, parse_cpl


class TestAssemblyClassifier(unittest.TestCase):
    def test_common_packages_and_chinese_hints(self):
        self.assertEqual(classify_footprint("QFN-32_5x5", "MCU", "U1"), "qfn")
        self.assertEqual(classify_footprint("SOT-223", "AMS1117", "U2"), "sot")
        self.assertEqual(classify_footprint("LED_0603", "RED", "D1"), "led")
        self.assertEqual(classify_footprint("", "10k", "R1"), "resistor")
        self.assertEqual(classify_footprint("", "100nF", "C1"), "capacitor")
        self.assertEqual(classify_footprint("电感", "4.7uH", "L1"), "inductor")

    def test_body_size(self):
        self.assertEqual(parse_body_size("R0603"), (1.6, 0.8))
        self.assertEqual(parse_body_size("QFN-32_5x5"), (5.0, 5.0))
        self.assertEqual(parse_body_size("QFN-48"), (7.0, 7.0))
        self.assertEqual(parse_body_size("SOT-223"), (6.5, 3.5))
        self.assertEqual(parse_body_size("USB-C-16P"), (9.0, 7.5))
        self.assertEqual(parse_body_size("SW_Push_6x6"), (6.0, 6.0))
        self.assertEqual(parse_body_size("Inductor_5x5"), (5.0, 5.0))
        self.assertEqual(parse_body_size("Crystal_SMD_5032"), (5.0, 3.2))
        self.assertEqual(parse_body_size("PinHeader_1x08_P2.54mm"), (20.32, 2.5))
        self.assertEqual(parse_body_size("PinHeader_2.54mm"), (20.32, 2.5))

    def test_joined_component_statistics(self):
        bom = parse_bom("bom.csv", b"Designator,Value,Footprint\nR1,10k,0603\nU1,MCU,QFN-32_5x5\n")
        cpl = parse_cpl("cpl.csv", b"Designator,Mid X,Mid Y,Layer,Rotation\nR1,1,1,Top,0\nU1,2,2,Top,0\n")
        stats = component_statistics(bom, cpl)
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["counts"]["resistor"], 1)
        self.assertEqual(stats["counts"]["qfn"], 1)


class TestPriceEstimate(unittest.TestCase):
    def test_free_size_and_larger_board_ranges(self):
        free = estimate_price((100, 100), 6, {"eligible": True})
        large = estimate_price((200, 100), 2, {"eligible": False})
        self.assertEqual(free["scenarios"]["5片"]["pcb_range_yuan"], [20, 35])
        self.assertGreater(large["scenarios"]["5片"]["pcb_range_yuan"][0], 20)
        self.assertIn("实时报价", large["disclaimer"])

    def test_unknown_size_is_explicit(self):
        result = estimate_price(None, None, {"eligible": None})
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["scenarios"], {})


if __name__ == "__main__":
    unittest.main()
