#!/usr/bin/env python3
"""Generate synthetic sample boards (no real design data).

  python examples/make_sample.py [output_dir]

Creates:
  sample_good.zip / sample_good_bom.csv / sample_good_cpl.csv
      a complete 2-layer 50x40mm board that should score high
  sample_broken.zip / sample_broken_bom.csv / sample_broken_cpl.csv
      missing outline, 0.10mm drill, BOM/CPL mismatch — should score low
"""
from __future__ import annotations

import os
import sys
import zipfile


def _c(mm: float) -> str:
    return f"{int(round(mm * 1_000_000)):010d}"


def _gerber(file_function: str, body: list[str], apertures: str) -> str:
    lines = ["%FSLAX46Y46*%", "%MOMM*%",
             f"%TF.FileFunction,{file_function}*%",
             apertures, "G01*", *body, "M02*"]
    return "\n".join(lines) + "\n"


def _rect(x0, y0, x1, y1, ap=10):
    return [f"D{ap}*", f"X{_c(x0)}Y{_c(y0)}D02*",
            f"X{_c(x1)}Y{_c(y0)}D01*", f"X{_c(x1)}Y{_c(y1)}D01*",
            f"X{_c(x0)}Y{_c(y1)}D01*", f"X{_c(x0)}Y{_c(y0)}D01*"]


def _flashes(points, ap=11):
    return [f"D{ap}*"] + [f"X{_c(x)}Y{_c(y)}D03*" for x, y in points]


PADS = [(10, 10), (20, 10), (30, 10), (10, 30), (20, 30), (30, 30)]


def board_files(broken: bool = False) -> dict[str, str]:
    ap_line = "%ADD10C,0.200*%\n%ADD11C,1.000*%"
    files = {
        "sample-TopLayer.GTL": _gerber(
            "Copper,L1,Top", _rect(2, 2, 48, 38) + _flashes(PADS), ap_line),
        "sample-BottomLayer.GBL": _gerber(
            "Copper,L2,Bot", _rect(2, 2, 48, 38) + _flashes(PADS), ap_line),
        "sample-TopSolderMask.GTS": _gerber(
            "Soldermask,Top", _flashes(PADS), ap_line),
        "sample-BottomSolderMask.GBS": _gerber(
            "Soldermask,Bot", _flashes(PADS), ap_line),
        "sample-TopSilkscreen.GTO": _gerber(
            "Legend,Top", _rect(5, 5, 15, 15), "%ADD10C,0.150*%"),
        "sample-BottomSilkscreen.GBO": _gerber(
            "Legend,Bot", _rect(5, 25, 15, 35), "%ADD10C,0.150*%"),
        "sample-TopPaste.GTP": _gerber("Paste,Top", _flashes(PADS), ap_line),
        "sample-BottomPaste.GBP": _gerber("Paste,Bot", _flashes(PADS), ap_line),
    }
    if not broken:
        files["sample-BoardOutline.GKO"] = _gerber(
            "Profile,NP", _rect(0, 0, 50, 40), "%ADD10C,0.100*%")
    drill_min = "0.100" if broken else "0.300"
    holes = "\n".join(f"X{x}Y{y}" for x, y in PADS)
    files["sample-Drill.DRL"] = (
        "M48\n;DRILL file (synthetic sample)\nMETRIC,TZ,000.000\n"
        f"T1C{drill_min}\nT2C0.800\n%\nG90\nG05\nT1\n{holes}\n"
        "T2\nX5Y5\nX45Y35\nM30\n")
    return files


GOOD_BOM = """Designator,Quantity,Value,Footprint,LCSC Part #
"R1,R2,R3",3,10k,0603,C25804
"C1,C2",2,100nF,0603,C14663
U1,1,AMS1117-3.3,SOT-223,C6186
"""

BROKEN_BOM = """Designator,Quantity,Value,Footprint,LCSC Part #
"R1,R2,R3",2,10k,0603,
"C1,C2",2,100nF,0603,C14663
"U1,U1",2,AMS1117-3.3,SOT-223,C6186
"""

GOOD_CPL = """Designator,Mid X,Mid Y,Layer,Rotation
R1,10,10,Top,0
R2,20,10,Top,90
R3,30,10,Top,0
C1,10,30,Top,0
C2,20,30,Bottom,180
U1,30,30,Top,0
"""

BROKEN_CPL = """Designator,Mid X,Mid Y,Layer,Rotation
R1,10,10,Top,0
R2,20,10,Top,
R3,30,10,Top,0
C1,10,30,Top,0
C2,20,30,Bottom,180
U1,30,30,Top,0
D9,40,20,Top,0
"""


def build(out_dir: str) -> dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    for name, broken, bom, cpl in (
            ("sample_good", False, GOOD_BOM, GOOD_CPL),
            ("sample_broken", True, BROKEN_BOM, BROKEN_CPL)):
        zip_path = os.path.join(out_dir, f"{name}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for fname, content in board_files(broken).items():
                zf.writestr(fname, content)
        bom_path = os.path.join(out_dir, f"{name}_bom.csv")
        cpl_path = os.path.join(out_dir, f"{name}_cpl.csv")
        open(bom_path, "w", encoding="utf-8").write(bom)
        open(cpl_path, "w", encoding="utf-8").write(cpl)
        paths[name] = zip_path
        paths[name + "_bom"] = bom_path
        paths[name + "_cpl"] = cpl_path
    return paths


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(
        os.path.abspath(__file__))
    for p in build(out).values():
        print(p)
