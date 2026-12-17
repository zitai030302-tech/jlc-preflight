#!/usr/bin/env python3
"""Generate synthetic sample boards (no real design data).

  python examples/make_sample.py [output_dir]

Creates:
  sample_good.zip / sample_good_bom.csv / sample_good_cpl.csv
      a complete 2-layer 50x40mm board that should score 100
  sample_broken.zip / sample_broken_bom.csv / sample_broken_cpl.csv
      missing outline, 0.10mm drill, BOM/CPL mismatch — scores 25

The geometry is deliberately board-like (QFN pad array, pin header,
0603 passives, vias, routed traces, copper pour, silkscreen text) so
the web preview demo looks like a real PCB. All coordinates invented.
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


def _path(points, ap=10):
    out = [f"D{ap}*", f"X{_c(points[0][0])}Y{_c(points[0][1])}D02*"]
    out += [f"X{_c(x)}Y{_c(y)}D01*" for x, y in points[1:]]
    return out


def _rect(x0, y0, x1, y1, ap=10):
    return _path([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], ap)


def _flashes(points, ap=11):
    return [f"D{ap}*"] + [f"X{_c(x)}Y{_c(y)}D03*" for x, y in points]


def _region(points):
    out = ["G36*", f"X{_c(points[0][0])}Y{_c(points[0][1])}D02*"]
    out += [f"X{_c(x)}Y{_c(y)}D01*" for x, y in points[1:]]
    out += [f"X{_c(points[0][0])}Y{_c(points[0][1])}D01*", "G37*"]
    return out


# --- invented board layout (50 x 40 mm) ---------------------------------
HEADER = [(8 + 4 * i, 36) for i in range(8)]            # pin header row
MOUNT = [(4, 4), (46, 4), (46, 36), (4, 36)]            # M3 mounting holes
FIDUCIALS = [(3, 3), (47, 3)]                           # assembly fiducials
TESTPOINTS = [(24, 34), (43, 24)]                       # labelled test pads
SENSOR_PADS = [(28.5, 17), (30.0, 17), (28.5, 19), (30.0, 19)]
# U1 QFN-ish pad array centred (16, 20), 8 pads per side
_q = [12.2 + 1.1 * i for i in range(8)]
QFN_T = [(x, 25.4) for x in _q]
QFN_B = [(x, 14.6) for x in _q]
QFN_L = [(10.6, 16.2 + 1.1 * i) for i in range(8)]
QFN_R = [(21.4, 16.2 + 1.1 * i) for i in range(8)]
PASSIVES = [(34, 30), (34, 26), (34, 22), (34, 16), (34, 12)]  # R1..R3 C1 C2
RC_PADS = [(x - 0.85, y) for x, y in PASSIVES] + \
          [(x + 0.85, y) for x, y in PASSIVES]
# Stitching follows routing corridors and the board edge. The irregular
# offsets keep the field from reading as a generated grid while leaving
# clearance around the QFN and sensor.
VIAS = [
    (5.2, 7.0), (9.2, 7.6), (14.1, 7.1), (19.8, 7.8),
    (26.4, 7.1), (32.8, 7.9), (39.3, 7.2), (45.0, 7.8),
    (5.8, 12.0), (8.0, 15.0), (7.1, 20.4), (5.7, 25.8),
    (7.8, 30.8), (6.0, 34.0), (25.4, 31.2), (29.2, 29.8),
    (34.7, 32.1), (40.1, 30.5), (44.8, 33.1), (26.6, 12.0),
    (29.8, 10.5), (35.7, 10.9), (41.8, 12.4), (45.9, 14.8),
    (24.9, 27.9), (27.2, 24.8), (29.3, 22.5), (33.0, 24.1),
    (37.0, 26.8), (42.1, 27.3), (11.4, 11.0), (14.4, 10.1),
    (18.6, 10.9),
]
THERMAL_VIAS = [(14.9, 18.9), (17.1, 18.9), (14.9, 21.1),
                (17.1, 21.1), (16.0, 20.0)]
VIAS += THERMAL_VIAS

APERTURES = "\n".join([
    "%ADD10C,0.200*%",    # signal trace
    "%ADD11C,1.000*%",    # round pad
    "%ADD12C,0.500*%",    # via
    "%ADD13R,0.900X0.450*%",   # QFN pad (horizontal)
    "%ADD14R,0.450X0.900*%",   # QFN pad (vertical)
    "%ADD15R,1.000X0.900*%",   # 0603 pad
    "%ADD16C,1.700*%",    # header pad
    "%ADD17C,4.200*%",    # mounting pad
    "%ADD18R,3.400X3.400*%",   # QFN thermal pad
    "%ADD20C,0.350*%",    # wider trace
    "%ADD21C,0.600*%",    # power trace
])


def _top_copper():
    body = []
    # Broad ground pour beneath the routed copper and mask clearances.
    body += _region([(1.2, 1.2), (48.8, 1.2), (48.8, 38.8), (1.2, 38.8)])
    # header -> U1 fanout (Manhattan + 45-degree bends)
    for i, (hx, hy) in enumerate(HEADER):
        tx, ty = QFN_T[i]
        lane, chamfer = 30 - i * 0.7, 0.8
        body += _path([(hx, hy), (hx, lane),
                       (hx + chamfer, lane - chamfer),
                       (tx - chamfer, lane - chamfer),
                       (tx, lane), (tx, ty)])
    # power trace (thick) header pin 1 -> U1 left side
    body += _path([(8, 36), (6, 36), (6, 20), (7.2, 18.8),
                   (9.8, 18.8), (10.6, 20)], ap=21)
    # U1 right side -> passives column
    for i, (px, py) in enumerate(PASSIVES):
        sx, sy = QFN_R[i + 1]
        bend = 24.5 + i * 1.3
        body += _path([(sx, sy), (bend, sy), (bend + 2.5, py),
                       (px - 0.85, py)], ap=20 if i == 0 else 10)
    # U1 bottom -> vias / pour stubs
    for x, y in QFN_B[::2]:
        body += _path([(x, y), (x, 11.5), (x + 2, 9.5)])
    # a few long signal routes to the right edge
    body += _path([(21.4, 23.9), (28, 23.9), (31, 20.9), (44, 20.9),
                   (46.5, 18.4)])
    body += _path([(34.85, 30), (40, 30), (43, 33), (46, 33)])
    body += _path([(34.85, 12), (41, 12), (44, 9), (46.5, 9)])
    body += _path([(21.4, 18.4), (25, 18.4), (27, 17), (28.5, 17)])
    body += _path([(30, 19), (33, 21), (38, 21), (43, 24)])
    # pads & vias
    body += _flashes(HEADER, ap=16)
    body += _flashes(MOUNT, ap=17)
    body += _flashes(QFN_T + QFN_B, ap=13)
    body += _flashes(QFN_L + QFN_R, ap=14)
    body += _flashes([(16, 20)], ap=18)
    body += _flashes(RC_PADS, ap=15)
    body += _flashes(SENSOR_PADS, ap=15)
    body += _flashes(TESTPOINTS, ap=11)
    body += _flashes(FIDUCIALS, ap=11)
    body += _flashes(VIAS, ap=12)
    return body


def _bottom_copper():
    body = []
    body += _region([(1.2, 1.2), (48.8, 1.2), (48.8, 38.8), (1.2, 38.8)])
    for i in range(6):
        y = 10 + i * 3.4
        body += _path([(5, y), (18 + i * 2, y), (24 + i * 2, y + 3),
                       (45, y + 3)], ap=20 if i == 2 else 10)
    body += _path([(12, 33), (12, 14), (15, 11), (30, 11)])
    body += _path([(40, 34), (40, 18), (37, 15), (37, 8)])
    body += _flashes(HEADER, ap=16)
    body += _flashes(MOUNT, ap=17)
    body += _flashes(VIAS, ap=12)
    body += _flashes([(33.15, 12), (34.85, 12)], ap=15)   # C2 bottom pads
    body += _flashes(TESTPOINTS, ap=11)
    return body


# tiny stroke font for silkscreen text (unit box, segments)
_FONT = {
    "A": [[(.05, 0), (.4, 1), (.75, 0)], [(.2, .38), (.62, .38)]],
    "J": [[(0.7, 1), (0.7, 0.2), (0.45, 0), (0.15, 0), (0, 0.2)]],
    "L": [[(0.1, 1), (0.1, 0), (0.75, 0)]],
    "C": [[(0.75, 0.85), (0.45, 1), (0.15, 0.85), (0.05, 0.5),
           (0.15, 0.15), (0.45, 0), (0.75, 0.15)]],
    "-": [[(0.1, 0.5), (0.7, 0.5)]],
    "0": [[(0.2, 0), (0.6, 0), (0.75, 0.25), (0.75, 0.75), (0.6, 1),
           (0.2, 1), (0.05, 0.75), (0.05, 0.25), (0.2, 0)]],
    "1": [[(0.25, 0.8), (0.5, 1), (0.5, 0)]],
    "2": [[(0.1, .8), (.25, 1), (.65, 1), (.75, .8), (.1, .1), (.75, .1)]],
    "3": [[(.1, .85), (.25, 1), (.65, 1), (.75, .85), (.55, .55), (.25, .55)],
          [(.55, .55), (.75, .2), (.6, 0), (.2, 0), (.05, .15)]],
    "4": [[(.65, 0), (.65, 1)], [(.65, 1), (.05, .35), (.75, .35)]],
    "5": [[(.72, 1), (.15, 1), (.08, .55), (.6, .55), (.75, .4),
           (.68, .08), (.45, 0), (.12, .08)]],
    "6": [[(.7, .9), (.55, 1), (.15, .8), (.05, .2), (.2, 0), (.6, 0), (.75, .2), (.6, .5), (.1, .5)]],
    "7": [[(.08, 1), (.75, 1), (.2, 0)]],
    "U": [[(0.1, 1), (0.1, 0.2), (0.4, 0), (0.7, 0.2), (0.7, 1)]],
    "R": [[(0.1, 0), (0.1, 1), (0.55, 1), (0.7, 0.8), (0.55, 0.55),
           (0.1, 0.55)], [(0.45, 0.55), (0.75, 0)]],
    "S": [[(0.75, 0.85), (0.55, 1), (0.15, 1), (0.05, 0.8),
           (0.65, 0.2), (0.55, 0), (0.15, 0), (0.05, 0.2)]],
    "E": [[(0.75, 1), (0.1, 1), (0.1, 0), (0.75, 0)],
          [(0.1, .5), (.6, .5)]],
    "B": [[(.1, 0), (.1, 1), (.55, 1), (.72, .83), (.72, .62), (.55, .5), (.1, .5)],
          [(.55, .5), (.75, .35), (.72, .12), (.55, 0), (.1, 0)]],
    "D": [[(.1, 0), (.1, 1), (.48, 1), (.75, .76), (.75, .24), (.48, 0), (.1, 0)]],
    "G": [[(.72, .82), (.55, 1), (.2, 1), (.05, .8), (.05, .2), (.2, 0), (.6, 0), (.75, .2), (.75, .45), (.42, .45)]],
    "I": [[(.1, 1), (.7, 1)], [(.4, 1), (.4, 0)], [(.1, 0), (.7, 0)]],
    "V": [[(.05, 1), (.4, 0), (.75, 1)]],
    "X": [[(.05, 1), (.75, 0)], [(.75, 1), (.05, 0)]],
    "Y": [[(.05, 1), (.4, .55), (.75, 1)], [(.4, .55), (.4, 0)]],
    "M": [[(.05, 0), (.05, 1), (.4, .55), (.75, 1), (.75, 0)]],
    "N": [[(0.1, 0), (0.1, 1), (0.75, 0), (0.75, 1)]],
    "O": [[(0.2, 0), (0.6, 0), (0.75, .2), (0.75, .8),
           (0.6, 1), (0.2, 1), (0.05, .8), (0.05, .2), (0.2, 0)]],
    "P": [[(.1, 0), (.1, 1), (.55, 1), (.72, .82), (.72, .63), (.55, .5), (.1, .5)]],
    "T": [[(0.05, 1), (0.75, 1)], [(0.4, 1), (0.4, 0)]],
}


def _silk_text(text, x, y, size=1.6):
    body = []
    for ch in text:
        for stroke in _FONT.get(ch, []):
            body += _path([(x + px * size, y + py * size)
                           for px, py in stroke], ap=10)
        x += size * 0.95
    return body


def _silk_label_centered(text, cx, y, size=.72):
    return _silk_text(text, cx - (len(text) * size * .95) / 2, y, size)


def _top_silk():
    body = []
    body += _rect(9.6, 13.6, 22.4, 26.4)
    body += _flashes([(10.4, 25.6)], ap=11)
    body += _rect(27.4, 15.8, 31.1, 20.2)
    body += _rect(22.8, 33.1, 25.2, 34.9)
    body += _rect(41.8, 23.1, 44.2, 24.9)
    # MCU and sensor labels remain outside their outlines for clean reading.
    body += _silk_label_centered("U1", 16, 27.5, .95)
    body += _silk_label_centered("U2", 29.25, 21.4, .78)
    body += _silk_label_centered("LDO", 29.25, 14.25, .64)
    body += _rect(23.2, 26.5, 26.8, 28.7)
    body += _silk_label_centered("Y1", 25, 29.0, .68)
    for i, (px, py) in enumerate(PASSIVES):
        body += _rect(px - 1.7, py - 0.95, px + 1.7, py + 0.95)
        ref = f"R{i + 1}" if i < 3 else f"C{i - 2}"
        body += _silk_label_centered(ref, px, py + 1.35, .68)
    body += _rect(40.8, 20.8, 44.6, 22.7)
    body += _silk_label_centered("D1", 42.7, 23.0, .68)
    body += _rect(5.4, 34.15, 38.6, 37.8)
    body += _rect(6.0, 35.05, 6.75, 35.8)
    pin_labels = ["3V3", "GND", "TX", "RX", "SCL", "SDA", "5V", "GND"]
    for (hx, _), label in zip(HEADER, pin_labels):
        body += _silk_label_centered(label, hx, 33.0, .54)
    body += _silk_text("SENSOR-01", 8.0, 38.45, size=.72)
    body += _silk_text("REV B", 25.8, 38.45, size=.62)
    body += _silk_text("2026-12", 35.5, 38.45, size=.62)
    body += _silk_label_centered("TP1", 24, 35.0, .62)
    body += _silk_label_centered("TP2", 43, 25.7, .62)
    return body


def board_files(broken: bool = False) -> dict[str, str]:
    silk_ap = "%ADD10C,0.150*%\n%ADD11C,0.600*%"
    files = {
        "sample-TopLayer.GTL": _gerber(
            "Copper,L1,Top", _top_copper(), APERTURES),
        "sample-BottomLayer.GBL": _gerber(
            "Copper,L2,Bot", _bottom_copper(), APERTURES),
        "sample-TopSolderMask.GTS": _gerber(
            "Soldermask,Top",
            _flashes(HEADER, 16) + _flashes(QFN_T + QFN_B, 13)
            + _flashes(QFN_L + QFN_R, 14) + _flashes(RC_PADS, 15)
            + _flashes(SENSOR_PADS, 15) + _flashes(TESTPOINTS, 11)
            + _flashes(FIDUCIALS, 11)
            + _flashes(MOUNT, 17), APERTURES),
        "sample-BottomSolderMask.GBS": _gerber(
            "Soldermask,Bot",
            _flashes(HEADER, 16) + _flashes(MOUNT, 17)
            + _flashes([(33.15, 12), (34.85, 12)], 15), APERTURES),
        "sample-TopSilkscreen.GTO": _gerber(
            "Legend,Top", _top_silk(), silk_ap),
        "sample-BottomSilkscreen.GBO": _gerber(
            "Legend,Bot",
            _rect(30, 6.5, 43, 9.5),
            silk_ap),
        "sample-TopPaste.GTP": _gerber(
            "Paste,Top",
            _flashes(QFN_T + QFN_B, 13) + _flashes(QFN_L + QFN_R, 14)
            + _flashes(RC_PADS, 15) + _flashes(SENSOR_PADS, 15), APERTURES),
        "sample-BottomPaste.GBP": _gerber(
            "Paste,Bot", _flashes([(33.15, 12), (34.85, 12)], 15),
            APERTURES),
    }
    if not broken:
        # rounded-corner outline approximated with chamfers
        outline = [(2, 0), (48, 0), (50, 2), (50, 38), (48, 40), (2, 40),
                   (0, 38), (0, 2), (2, 0)]
        files["sample-BoardOutline.GKO"] = _gerber(
            "Profile,NP", _path(outline), "%ADD10C,0.100*%")
    drill_min = "0.100" if broken else "0.300"
    via_holes = "\n".join(f"X{x:.1f}Y{y:.1f}" for x, y in VIAS)
    header_holes = "\n".join(f"X{x:.1f}Y{y:.1f}" for x, y in HEADER)
    mount_holes = "\n".join(f"X{x:.1f}Y{y:.1f}" for x, y in MOUNT)
    files["sample-Drill.DRL"] = (
        "M48\n;DRILL file (synthetic sample)\nMETRIC,TZ,000.000\n"
        f"T1C{drill_min}\nT2C0.800\nT3C3.200\n%\nG90\nG05\n"
        f"T1\n{via_holes}\nT2\n{header_holes}\nT3\n{mount_holes}\nM30\n")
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
R1,34,30,Top,0
R2,34,26,Top,90
R3,34,22,Top,0
C1,34,16,Top,0
C2,34,12,Bottom,180
U1,16,20,Top,0
"""

BROKEN_CPL = """Designator,Mid X,Mid Y,Layer,Rotation
R1,34,30,Top,0
R2,34,26,Top,
R3,34,22,Top,0
C1,34,16,Top,0
C2,34,12,Bottom,180
U1,16,20,Top,0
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
