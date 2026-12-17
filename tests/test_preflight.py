import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))

from jlc_preflight import gerber as G
from jlc_preflight.bomcpl import parse_bom, parse_cpl
from jlc_preflight.checker import (free_prototype_eligibility, run_check,
                                   write_order_package)
from jlc_preflight.cli import main as cli_main
from jlc_preflight.drill import parse_drill
import make_sample


class TestLayerId(unittest.TestCase):
    def test_extensions(self):
        self.assertEqual(G.identify_layer("a.GTL"), G.TOP_CU)
        self.assertEqual(G.identify_layer("a.GBL"), G.BOT_CU)
        self.assertEqual(G.identify_layer("a.GKO"), G.OUTLINE)
        self.assertEqual(G.identify_layer("a.G2"), G.INNER_CU)
        self.assertEqual(G.identify_layer("a.DRL"), G.DRILL)

    def test_easyeda_names(self):
        self.assertEqual(G.identify_layer("Gerber_TopLayer.GTL"), G.TOP_CU)
        self.assertEqual(G.identify_layer("Gerber_BoardOutlineLayer.GKO"),
                         G.OUTLINE)
        self.assertEqual(G.identify_layer("Gerber_BottomSolderMaskLayer.GBS"),
                         G.BOT_MASK)

    def test_x2_wins_over_name(self):
        head = "%TF.FileFunction,Copper,L3,Inr*%"
        self.assertEqual(G.identify_layer("weird.GTL", head), G.INNER_CU)
        head = "%TF.FileFunction,Profile,NP*%"
        self.assertEqual(G.identify_layer("weird.GBR", head), G.OUTLINE)


class TestGerberParse(unittest.TestCase):
    def test_bbox_and_aperture(self):
        text = ("%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.200*%\n"
                "G54D10*\nX0000000000Y0000000000D02*\n"
                "X0050000000Y0040000000D01*\nM02*\n")
        info = G.parse_gerber("x.GKO", text)
        self.assertEqual(info.units, "mm")
        self.assertAlmostEqual(info.width_mm, 50.0)
        self.assertAlmostEqual(info.height_mm, 40.0)
        self.assertAlmostEqual(info.min_draw_aperture_mm, 0.2)

    def test_inch_units(self):
        text = ("%FSLAX24Y24*%\n%MOIN*%\n%ADD10C,0.010*%\nD10*\n"
                "X000000Y000000D02*\nX010000Y010000D01*\nM02*\n")
        info = G.parse_gerber("x.GTL", text)
        self.assertEqual(info.units, "inch")
        self.assertAlmostEqual(info.width_mm, 25.4, places=3)


class TestDrill(unittest.TestCase):
    def test_parse(self):
        text = ("M48\nMETRIC,TZ,000.000\nT1C0.300\nT2C0.800\n%\nG90\n"
                "T1\nX10Y10\nX20Y10\nT2\nX5Y5\nM30\n")
        d = parse_drill("x.DRL", text)
        self.assertEqual(d.hole_count, 3)
        self.assertAlmostEqual(d.min_diameter, 0.3)
        self.assertAlmostEqual(d.max_diameter, 0.8)

    def test_slot(self):
        text = "M48\nMETRIC\nT1C0.500\n%\nT1\nX10Y10G85X12Y10\nM30\n"
        d = parse_drill("x.DRL", text)
        self.assertEqual(d.slot_count, 1)


class TestBomCpl(unittest.TestCase):
    def test_bom_issues(self):
        bom = parse_bom("bom.csv", make_sample.BROKEN_BOM.encode())
        self.assertIn("U1", bom.duplicates)
        self.assertTrue(bom.missing_lcsc)
        self.assertTrue(bom.qty_mismatch)

    def test_bom_chinese_headers(self):
        csv_text = "位号,数量,值,封装,立创编号\n\"R1,R2\",2,10k,0603,C25804\n"
        bom = parse_bom("bom.csv", csv_text.encode("utf-8"))
        self.assertEqual(bom.designators, ["R1", "R2"])
        self.assertFalse(bom.missing_lcsc)

    def test_cpl_sides(self):
        cpl = parse_cpl("cpl.csv", make_sample.GOOD_CPL.encode())
        self.assertEqual(cpl.top_count, 5)
        self.assertEqual(cpl.bottom_count, 1)


class TestEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.paths = make_sample.build(cls.tmp)

    def test_good_scores_high(self):
        r = run_check(self.paths["sample_good"],
                      bom_path=self.paths["sample_good_bom"],
                      cpl_path=self.paths["sample_good_cpl"])
        self.assertEqual(r.layer_count, 2)
        self.assertEqual(r.board_size_mm, (50.0, 40.0))
        self.assertGreaterEqual(r.score, 90)
        self.assertEqual(r.summary()["下单前必改"], [])

    def test_broken_scores_low(self):
        r = run_check(self.paths["sample_broken"],
                      bom_path=self.paths["sample_broken_bom"],
                      cpl_path=self.paths["sample_broken_cpl"])
        self.assertLess(r.score, 60)
        titles = " ".join(r.summary()["下单前必改"])
        self.assertIn("板框", titles)
        self.assertIn("孔径", titles)

    def test_cli_exit_codes(self):
        self.assertEqual(cli_main(["check", self.paths["sample_good"]]), 0)
        self.assertEqual(cli_main(["check", self.paths["sample_broken"]]), 1)

    def test_cli_pack_option(self):
        out = os.path.join(self.tmp, "cli-order.zip")
        rc = cli_main(["check", self.paths["sample_good"],
                       "--bom", self.paths["sample_good_bom"],
                       "--cpl", self.paths["sample_good_cpl"],
                       "--pack", out, "--json"])
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.isfile(out))

    def test_directory_input(self):
        import zipfile
        d = os.path.join(self.tmp, "unzipped")
        os.makedirs(d, exist_ok=True)
        with zipfile.ZipFile(self.paths["sample_good"]) as zf:
            zf.extractall(d)
        r = run_check(d)
        self.assertGreaterEqual(r.score, 90)


class TestFreePrototypeEligibility(unittest.TestCase):
    def test_exact_boundaries_are_in_range(self):
        r = free_prototype_eligibility((100.0, 100.0), 6)
        self.assertTrue(r["eligible"])
        self.assertEqual(r["excess_mm"], {})

    def test_size_just_over_limit_reports_excess(self):
        r = free_prototype_eligibility((100.1, 100.0), 6)
        self.assertFalse(r["eligible"])
        self.assertAlmostEqual(r["excess_mm"]["length"], 0.1)
        self.assertIn("0.1mm", r["hint"])

    def test_layer_just_over_limit(self):
        r = free_prototype_eligibility((100.0, 100.0), 7)
        self.assertFalse(r["eligible"])
        self.assertFalse(r["layers_ok"])
        self.assertIn("7", r["hint"])

    def test_unknown_size_does_not_promise_free_order(self):
        r = free_prototype_eligibility(None, 6)
        self.assertIsNone(r["eligible"])
        self.assertIsNone(r["size_ok"])
        self.assertEqual(r["status"], "unknown")


if __name__ == "__main__":
    unittest.main()


class TestLayerIdVariants(unittest.TestCase):
    def test_kicad_names_without_x2(self):
        self.assertEqual(G.identify_layer("board-F_Cu.gbr"), G.TOP_CU)
        self.assertEqual(G.identify_layer("board-B_Cu.gbr"), G.BOT_CU)
        self.assertEqual(G.identify_layer("board-In2_Cu.gbr"), G.INNER_CU)
        self.assertEqual(G.identify_layer("board-F_Mask.gbr"), G.TOP_MASK)
        self.assertEqual(G.identify_layer("board-B_Silkscreen.gbr"), G.BOT_SILK)
        self.assertEqual(G.identify_layer("board-Edge_Cuts.gm1"), G.OUTLINE)

    def test_altium_and_protel(self):
        self.assertEqual(G.identify_layer("a.G1"), G.INNER_CU)
        self.assertEqual(G.identify_layer("a.GPT"), G.TOP_PASTE)
        self.assertEqual(G.identify_layer("a.GPB"), G.BOT_PASTE)

    def test_x2_multilayer_bottom(self):
        # 4-layer board: bottom copper is L4, not "Copper,Bot".
        head = "%TF.FileFunction,Copper,L4,Bot*%"
        self.assertEqual(G.identify_layer("x.gbr", head), G.BOT_CU)
        head = "%TF.FileFunction,Copper,L2,Inr*%"
        self.assertEqual(G.identify_layer("x.gbr", head), G.INNER_CU)
        head = "%TF.FileFunction,Plated,1,4,PTH*%"
        self.assertEqual(G.identify_layer("x.gbr", head), G.DRILL)

    def test_chinese_names(self):
        self.assertEqual(G.identify_layer("顶层线路.gbr"), G.TOP_CU)
        self.assertEqual(G.identify_layer("底层阻焊.gbr"), G.BOT_MASK)
        self.assertEqual(G.identify_layer("板框.gbr"), G.OUTLINE)


class TestGerberEdgeCases(unittest.TestCase):
    def test_modal_coordinates(self):
        # Second point omits D01 (modal operation).
        text = ("%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.200*%\nD10*\n"
                "X0000000000Y0000000000D02*\nX0050000000Y0000000000D01*\n"
                "X0050000000Y0040000000*\nM02*\n")
        info = G.parse_gerber("x.GKO", text)
        self.assertAlmostEqual(info.width_mm, 50.0)
        self.assertAlmostEqual(info.height_mm, 40.0)

    def test_trailing_zero_omission(self):
        text = ("%FSTAX24Y24*%\n%MOMM*%\n%ADD10C,0.200*%\nD10*\n"
                "X0Y0D02*\nX1Y1D01*\nM02*\n")   # 10.0000mm with TZ omission
        info = G.parse_gerber("x.GKO", text)
        self.assertAlmostEqual(info.width_mm, 10.0)

    def test_empty_text(self):
        info = G.parse_gerber("x.GTL", "")
        self.assertIsNone(info.bbox)


class TestDrillVariants(unittest.TestCase):
    def test_inch_units(self):
        text = ("M48\nINCH,LZ,000.000\nT1C0.012\n%\nG90\nT1\n"
                "X1000Y1000\nM30\n")
        d = parse_drill("x.DRL", text)
        self.assertAlmostEqual(d.min_diameter, 0.012 * 25.4, places=4)
        self.assertEqual(d.hole_count, 1)

    def test_decimal_coordinates_and_g81(self):
        text = ("M48\nMETRIC,TZ,000.000\nT1C0.300\n%\nG90\nG05\nT1\n"
                "G81X10.5Y20.25\nX11.5Y20.25\nM30\n")
        d = parse_drill("x.DRL", text)
        self.assertEqual(d.hole_count, 2)


class TestBomCplVariants(unittest.TestCase):
    def test_kicad_pos_file(self):
        data = (b"# Module positions\n# Ref Val Package PosX PosY Rot Side\n"
                b"R1 10k 0603 10.0 20.0 90 top\n"
                b"C1 100n 0603 15.0 20.0 0 bottom\n")
        cpl = parse_cpl("board-pos.csv", data)
        self.assertEqual(cpl.designators, ["R1", "C1"])
        self.assertEqual((cpl.top_count, cpl.bottom_count), (1, 1))

    def test_altium_pick_place_txt(self):
        data = (b"Designator Footprint Mid X Mid Y Ref X Ref Y Layer Rotation\n"
                b"R1 0603 10 20 10 20 TopLayer 90\n"
                b"U1 SOT-223 30 40 30 40 BottomLayer 180\n")
        cpl = parse_cpl("Pick Place.txt", data)
        self.assertEqual(cpl.designators, ["R1", "U1"])
        self.assertEqual((cpl.top_count, cpl.bottom_count), (1, 1))

    def test_lceda_bom_and_dnp(self):
        data = ("位号,数量,封装,供应商料号\n"
                "\"R1,R2\",2,0603,C25804\nTP1,0,TP,\n").encode("utf-8")
        bom = parse_bom("BOM_board.xlsx.csv", data)
        self.assertEqual(bom.designators, ["R1", "R2"])
        self.assertEqual(bom.dnp_rows, 1)
        self.assertFalse(bom.missing_lcsc)

    def test_gbk_encoded_bom(self):
        data = "位号,数量,封装,立创编号\nR1,1,0603,C25804\n".encode("gbk")
        bom = parse_bom("bom.csv", data)
        self.assertEqual(bom.designators, ["R1"])

    def test_cpl_duplicates(self):
        data = b"Designator,Mid X,Mid Y,Layer,Rotation\nR1,1,1,Top,0\nR1,2,2,Top,0\n"
        cpl = parse_cpl("cpl.csv", data)
        self.assertEqual(cpl.duplicates, ["R1"])

    def test_missing_lcsc_has_reference_search_link(self):
        data = b"Designator,Value,Footprint,LCSC Part #\nR1,10k,0603,\n"
        bom = parse_bom("bom.csv", data)
        self.assertEqual(len(bom.missing_lcsc_links), 1)
        link = bom.missing_lcsc_links[0]
        self.assertEqual(link["keyword"], "10k 0603")
        self.assertIn("so.szlcsc.com/global.html?k=10k%200603", link["url"])

    def test_cpl_unit_hint_and_coordinates(self):
        data = (b"Designator,Mid X,Mid Y,Layer,Rotation\n"
                b"R1,10mil,20mil,Top,0\n")
        cpl = parse_cpl("cpl.csv", data)
        self.assertTrue(cpl.unit_suspect)
        self.assertTrue(cpl.coordinates)
        self.assertEqual(cpl.coordinates[0], ("R1", 10.0, 20.0))


class TestRobustness(unittest.TestCase):
    def test_corrupt_zip_clear_error(self):
        from jlc_preflight.checker import PreflightError
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as fh:
            fh.write(b"not a zip at all")
            path = fh.name
        with self.assertRaises(PreflightError):
            run_check(path)
        self.assertEqual(cli_main(["check", path]), 2)

    def test_empty_zip_no_traceback(self):
        import zipfile
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as fh:
            path = fh.name
        zipfile.ZipFile(path, "w").close()
        r = run_check(path)
        self.assertEqual(r.score, 0)
        self.assertTrue(r.summary()["下单前必改"])

    def test_nested_folder_and_empty_file(self):
        import zipfile
        files = make_sample.board_files(broken=False)
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as fh:
            path = fh.name
        with zipfile.ZipFile(path, "w") as zf:
            for name, content in files.items():
                zf.writestr(f"gerber/{name}", content)
            zf.writestr("gerber/empty.GTO", "")
        r = run_check(path)
        titles = " ".join(f.title for f in r.findings)
        self.assertIn("子文件夹", titles)
        self.assertIn("文件为空", titles)

    def test_two_drill_files_tool_numbers_not_conflated(self):
        # PTH T1 = 0.3mm, NPTH T1 = 3.2mm: merged min must stay 0.3.
        import zipfile
        files = make_sample.board_files(broken=False)
        files["sample-Drill.DRL"] = (
            "M48\nMETRIC,TZ,000.000\nT1C0.300\n%\nG90\nT1\nX10Y10\nM30\n")
        files["sample-NPTH.DRL"] = (
            "M48\nMETRIC,TZ,000.000\nT1C3.200\n%\nG90\nT1\nX5Y5\nM30\n")
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as fh:
            path = fh.name
        with zipfile.ZipFile(path, "w") as zf:
            for name, content in files.items():
                zf.writestr(name, content)
        r = run_check(path)
        self.assertAlmostEqual(r.drill.min_diameter, 0.3)
        self.assertAlmostEqual(r.drill.max_diameter, 3.2)
        self.assertEqual(r.drill.hole_count, 2)

    def test_cpl_outside_board_warns(self):
        tmp = tempfile.mkdtemp()
        paths = make_sample.build(tmp)
        cpl_path = os.path.join(tmp, "outside.csv")
        with open(cpl_path, "w", encoding="utf-8") as fh:
            fh.write("Designator,Mid X,Mid Y,Layer,Rotation\n"
                     "R1,80,20,Top,0\n")
        r = run_check(paths["sample_good"],
                      bom_path=paths["sample_good_bom"],
                      cpl_path=cpl_path)
        outside = [f for f in r.findings if "板框外" in f.title]
        self.assertTrue(outside)
        self.assertEqual(r.cpl.outside_board, 1)

    def test_order_package_contains_named_files_and_summary(self):
        tmp = tempfile.mkdtemp()
        paths = make_sample.build(tmp)
        out = os.path.join(tmp, "order.zip")
        r = run_check(paths["sample_good"],
                      bom_path=paths["sample_good_bom"],
                      cpl_path=paths["sample_good_cpl"])
        write_order_package(out, paths["sample_good"], r,
                            paths["sample_good_bom"], paths["sample_good_cpl"])
        import zipfile
        with zipfile.ZipFile(out) as zf:
            names = set(zf.namelist())
            self.assertIn("Gerber_原始下单包.zip", names)
            self.assertIn("BOM_物料清单.csv", names)
            self.assertIn("CPL_坐标文件.csv", names)
            note = zf.read("下单说明.txt").decode("utf-8")
            self.assertIn("评分：100/100", note)


class TestV03GeometryAndEdgeChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.paths = make_sample.build(cls.tmp)

    def _zip_with(self, files):
        import zipfile
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as fh:
            path = fh.name
        with zipfile.ZipFile(path, "w") as zf:
            for name, content in files.items():
                zf.writestr(name, content)
        return path

    def test_geometry_retained(self):
        files = make_sample.board_files(broken=False)
        info = G.parse_gerber("sample-TopLayer.GTL",
                              files["sample-TopLayer.GTL"])
        kinds = {item[0] for item in info.geometry}
        self.assertEqual(kinds, {"seg", "flash", "region"})
        self.assertGreater(len(info.geometry), 100)

    def test_drill_positions_parsed(self):
        d = parse_drill("x.DRL",
                        "M48\nMETRIC,TZ,000.000\nT1C0.300\n%\nG90\nT1\n"
                        "X10.5Y20.0\nX11.5\nM30\n")
        self.assertEqual(len(d.holes), 2)
        self.assertAlmostEqual(d.holes[0][0], 10.5)
        self.assertAlmostEqual(d.holes[1][1], 20.0)   # modal Y retained
        self.assertAlmostEqual(d.holes[0][2], 0.3)

    def test_good_board_edge_checks_pass(self):
        r = run_check(self.paths["sample_good"],
                      bom_path=self.paths["sample_good_bom"],
                      cpl_path=self.paths["sample_good_cpl"])
        self.assertEqual(r.score, 100)
        titles = " ".join(f.title for f in r.findings if f.level == "pass")
        self.assertIn("铜箔到板边", titles)
        self.assertIn("钻孔距板边", titles)
        self.assertIn("板框轮廓闭合", titles)

    def test_copper_too_close_to_edge_warns_not_fails(self):
        files = make_sample.board_files(broken=False)
        # add a trace hugging the left edge (x=0.05mm)
        files["sample-TopLayer.GTL"] = files["sample-TopLayer.GTL"].replace(
            "M02*", "D10*\nX000050000Y0010000000D02*\n"
                    "X000050000Y0030000000D01*\nM02*")
        r = run_check(self._zip_with(files))
        edge = [f for f in r.findings if "铜箔到板边" in f.title]
        self.assertTrue(edge and edge[0].level == "warn")
        self.assertTrue(edge[0].fix)

    def test_hole_too_close_to_edge_warns(self):
        files = make_sample.board_files(broken=False)
        files["sample-Drill.DRL"] = files["sample-Drill.DRL"].replace(
            "M30", "T2\nX0.4Y20.0\nM30")
        r = run_check(self._zip_with(files))
        edge = [f for f in r.findings if "钻孔距板边" in f.title]
        self.assertTrue(edge and edge[0].level == "warn")

    def test_open_outline_warns(self):
        files = make_sample.board_files(broken=False)
        c = make_sample._c
        files["sample-BoardOutline.GKO"] = make_sample._gerber(
            "Profile,NP",
            [f"D10*", f"X{c(0)}Y{c(0)}D02*", f"X{c(50)}Y{c(0)}D01*",
             f"X{c(50)}Y{c(40)}D01*", f"X{c(0)}Y{c(40)}D01*"],  # not closed
            "%ADD10C,0.100*%")
        r = run_check(self._zip_with(files))
        open_f = [f for f in r.findings if "未闭合" in f.title]
        self.assertTrue(open_f and open_f[0].level == "warn")

    def test_order_checklist_generated(self):
        r = run_check(self.paths["sample_good"],
                      bom_path=self.paths["sample_good_bom"],
                      cpl_path=self.paths["sample_good_cpl"])
        items = {it["item"]: it["value"] for it in r.order_checklist}
        self.assertEqual(items["层数"], "2 层")
        self.assertIn("50", items["板子尺寸"])
        self.assertIn("0.3", items["最小孔径"])
        self.assertIn("BOM + 坐标文件齐全", items["SMT 贴片资料"])
        d = r.to_dict()
        self.assertEqual(d["order_checklist"], r.order_checklist)
        self.assertAlmostEqual(d["min_trace_mm"], 0.2)

    def test_broken_board_keeps_original_four_fails(self):
        r = run_check(self.paths["sample_broken"],
                      bom_path=self.paths["sample_broken_bom"],
                      cpl_path=self.paths["sample_broken_cpl"])
        self.assertEqual(r.score, 25)
        fails = [f.title for f in r.findings if f.level == "fail"]
        self.assertEqual(len(fails), 4)
        self.assertTrue(all(f.fix for f in r.findings
                            if f.level == "fail"))
