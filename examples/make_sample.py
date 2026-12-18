#!/usr/bin/env python3
"""Generate synthetic sample boards (no real design data).

  python examples/make_sample.py [output_dir]

Creates:
  sample_good.zip / sample_good_bom.csv / sample_good_cpl.csv
      a complete 2-layer 50x40mm board that should score 100
  sample_broken.zip / sample_broken_bom.csv / sample_broken_cpl.csv
      missing outline, 0.10mm drill, BOM/CPL mismatch — scores 25

The geometry is deliberately board-like (USB-C receptacle contacts, QFN MCU
fanout, crystal/load capacitors, pin header, 0603 passives, vias, routed
traces, copper pour, silkscreen text) so
the web preview demo looks like a real PCB. All coordinates invented.
"""
from __future__ import annotations

import os
import sys
import math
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


def _circle(cx, cy, r=3.0, ap=10, segments=24):
    """Silkscreen keepout circle approximated with short line segments.

    The old octagonal marker read as a large decorative donut at thumbnail
    scale.  A real M3 mounting hole gets a quiet circular keepout instead.
    """
    pts = [(cx + r, cy)]
    for i in range(1, segments + 1):
        a = 2.0 * math.pi * i / segments
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return _path(pts, ap)

# Kept as a private compatibility alias for callers that imported the old
# helper while producing the same circular keepout geometry.
_octagon = _circle


def _region(points):
    out = ["G36*", f"X{_c(points[0][0])}Y{_c(points[0][1])}D02*"]
    out += [f"X{_c(x)}Y{_c(y)}D01*" for x, y in points[1:]]
    out += [f"X{_c(points[0][0])}Y{_c(points[0][1])}D01*", "G37*"]
    return out


# --- invented board layout (50 x 40 mm) ---------------------------------
HEADER = [(8 + 2.54 * i, 36) for i in range(8)]            # pin header row
MOUNT = [(4, 4), (46, 4), (46, 36), (4, 36)]            # M3 mounting holes
FIDUCIALS = [(8, 2.6), (42, 2.6)]                           # assembly fiducials
TESTPOINTS = [(24, 34), (43, 24)]                       # labelled test pads
# Environmental sensor footprint sits in the lower-middle with local decoupling.
SENSOR_PADS = [(27.0, 8.5), (28.5, 8.5), (27.0, 10.5), (28.5, 10.5)]
SENSOR_AUX = [(25.0, 8.5), (25.0, 10.5), (30.5, 8.5), (30.5, 10.5)]
# Three indicator LEDs, a user button, and test pads fill the lower-right IO area.
LED_ROW = [(37.5, 12.0), (40.5, 12.0), (43.5, 12.0)]
# Keep the two 6 mm tactile switches visibly separate in the placement
# sample. Their 8 mm centre spacing leaves a 2 mm gap between pads. Each
# package has four corner solder tabs. Keep the centres separate for CPL and
# silkscreen labels while using the tabs for copper, mask, and paste layers.
BUTTON_CENTERS = [(33.0, 6.0), (41.0, 6.0)]
BUTTON_PADS = [
    (cx + dx, cy + dy)
    for cx, cy in BUTTON_CENTERS
    for dx, dy in ((-2.2, -2.2), (2.2, -2.2),
                   (-2.2, 2.2), (2.2, 2.2))
]
# USB-C receptacle footprint at the left edge.  The shell pads are broad
# copper anchors and the fine-pitch contacts make the sample read like a
# practical student dev board in the preview.
USB_FINE = [(3.0 + 0.5 * i, 9.5) for i in range(12)]
USB_SHELL = [(2.8, 5.5), (2.8, 13.5), (10.8, 5.5), (10.8, 13.5)]
USB_CC = [(10.8, 7.0), (12.4, 7.0), (10.8, 12.0), (12.4, 12.0)]
# Crystal and load-cap pads beside the MCU.
CRYSTAL_PADS = [(24.0, 28.0), (26.0, 28.0)]
CRYSTAL_LOAD = [(22.8, 30.0), (27.2, 30.0), (22.8, 31.8), (27.2, 31.8)]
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
# A few layer-transition vias sit at the ends of shared QFN escape bends.
VIAS += [(28.8, 21.6), (41.3, 27.7), (26.8, 16.1), (34.8, 14.2)]
THERMAL_VIAS = [(16.0 + dx, 20.0 + dy) for dy in (-0.9, 0.0, 0.9)
                for dx in (-0.9, 0.0, 0.9)]
VIAS += THERMAL_VIAS

APERTURES = "\n".join([
    "%ADD10C,0.200*%",    # signal trace
    "%ADD11C,1.000*%",    # round pad
    "%ADD12C,0.500*%",    # via
    "%ADD13R,0.900X0.450*%",   # QFN pad (horizontal)
    "%ADD14R,0.450X0.900*%",   # QFN pad (vertical)
    "%ADD15R,1.000X0.900*%",   # 0603 pad
    "%ADD16C,1.700*%",    # header pad
    "%ADD17C,4.200*%",    # M3 plated annulus around a 3.2mm drill
    "%ADD18R,3.400X3.400*%",   # QFN thermal pad
    "%ADD20C,0.350*%",    # wider trace
    "%ADD21C,0.600*%",    # power trace
    "%ADD22R,1.800X1.200*%",   # USB-C shell pad
    "%ADD23R,0.700X0.300*%",   # USB-C fine contact
    "%ADD24R,1.000X0.600*%",   # crystal pad
])

# The synthetic board is also used as a spacing regression fixture.  Its
# copper fixture uses sparse reference routes so the good board has a clear
# measured pass while the broken board can add one known 0.05 mm defect.
APERTURES_SAFE = "\n".join([
    "%ADD10C,0.200*%",
    "%ADD11C,1.000*%",
    "%ADD12C,0.450*%",
    "%ADD13R,0.900X0.450*%",
    "%ADD14R,0.450X0.900*%",
    "%ADD15R,1.000X0.900*%",
    "%ADD16C,1.700*%",
    "%ADD17C,4.200*%",
    "%ADD18R,3.400X3.400*%",
    "%ADD20C,0.350*%",
    "%ADD21C,0.600*%",
    "%ADD22R,1.800X1.200*%",
    "%ADD23R,0.700X0.300*%",
    "%ADD24R,1.000X0.600*%",
    "%ADD30C,0.500*%",
])


def _top_copper_spacing_fixture():
    """Compact copper geometry used by the spacing regression samples."""
    body = _region([(1.2, 1.2), (48.8, 1.2), (48.8, 38.8), (1.2, 38.8)])
    body += _path([(1.5, 1.5), (48.5, 1.5)], ap=10)
    body += _path([(1.5, 1.5), (1.5, 38.5)], ap=10)
    body += _flashes(HEADER, ap=16)
    body += _flashes(MOUNT, ap=17)
    body += _flashes(QFN_T + QFN_B, ap=13)
    body += _flashes(QFN_L + QFN_R, ap=14)
    body += _flashes([(16, 20)], ap=18)
    body += _flashes(RC_PADS, ap=15)
    body += _flashes(SENSOR_PADS + SENSOR_AUX, ap=15)
    body += _flashes(LED_ROW + BUTTON_PADS, ap=15)
    body += _flashes(USB_CC, ap=15)
    body += _flashes(USB_FINE, ap=23)
    body += _flashes(USB_SHELL, ap=22)
    body += _flashes(CRYSTAL_PADS + CRYSTAL_LOAD, ap=24)
    body += _flashes(TESTPOINTS, ap=11)
    body += _flashes(FIDUCIALS, ap=11)
    body += _flashes(VIAS, ap=12)
    return body


def _bottom_copper_spacing_fixture():
    body = _region([(1.2, 1.2), (48.8, 1.2), (48.8, 38.8), (1.2, 38.8)])
    body += _path([(1.5, 38.5), (48.5, 38.5)], ap=10)
    body += _path([(48.5, 1.5), (48.5, 38.5)], ap=10)
    body += _flashes(HEADER, ap=16)
    body += _flashes(MOUNT, ap=17)
    body += _flashes(VIAS, ap=12)
    body += _flashes(LED_ROW + BUTTON_PADS, ap=15)
    body += _flashes(SENSOR_PADS + SENSOR_AUX, ap=15)
    body += _flashes([(33.15, 12), (34.85, 12)], ap=15)
    body += _flashes(TESTPOINTS, ap=11)
    body += _flashes(USB_FINE, ap=23)
    body += _flashes(USB_SHELL, ap=22)
    return body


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
    # Keep the long QFN escapes in shared channels. Short 45-degree turns
    # avoid radial lines crossing the open centre of the board.
    body += _path([(21.4, 23.9), (26.5, 23.9), (28.8, 21.6),
                   (37, 21.6), (39.2, 19.4), (46.5, 19.4)])
    # A short USB high-speed differential pair leaves adjacent QFN pads with
    # matched, gently staggered 45-degree bends.  The pair is deliberately
    # close and parallel without becoming a perfectly geometric bundle.
    body += _path([(21.4, 22.8), (24.0, 22.8), (26.1, 24.0),
                   (30.8, 24.0), (33.0, 26.2), (38.6, 26.2)])
    body += _path([(21.4, 23.9), (24.0, 23.9), (26.1, 25.1),
                   (30.8, 25.1), (33.0, 27.3), (38.6, 27.3)])
    body += _path([(34.85, 30), (39, 30), (41.3, 27.7), (46, 27.7)])
    body += _path([(34.85, 12), (39.5, 12), (41.8, 9.7), (46.5, 9.7)])
    body += _path([(21.4, 18.4), (24.5, 18.4), (26.8, 16.1), (26.8, 10.5)])
    body += _path([(30, 19), (33, 19), (35.3, 21.3), (41, 21.3), (43.3, 23.6)])
    # Lower sensor bus and indicator fanout make the whole board electrically busy.
    body += _path([(21.4, 16.2), (24, 14), (27, 10.5), (27, 8.5)], ap=20)
    body += _path([(21.4, 17.3), (25, 15), (29, 12), (30.5, 10.5)])
    body += _path([(20.3, 16.2), (23, 12), (28, 7), (33, 7)], ap=21)
    body += _path([(21.4, 20.6), (25, 18.8), (27.3, 16.5),
                   (32.5, 16.5), (34.8, 14.2), (37.5, 7)], ap=20)
    body += _path([(21.4, 21.7), (26, 20.2), (28.3, 17.9),
                   (34, 17.9), (36.3, 15.6), (40.5, 7)])
    body += _path([(21.4, 22.8), (27, 22.8), (29.3, 20.5),
                   (35.5, 20.5), (37.8, 18.2), (43.5, 7)])
    body += _path([(10.8, 5.5), (11.8, 7.0)], ap=20)
    body += _path([(13.4, 7.0), (16.0, 11.0), (10.6, 16.2)], ap=20)
    body += _path([(10.8, 13.5), (11.8, 12.0)], ap=20)
    body += _path([(13.4, 12.0), (15.0, 14.0), (10.6, 17.3)], ap=20)
    # USB-C contact fanout.  The contacts first enter a short local breakout
    # corridor, then take varied 45-degree escapes to the MCU's left side.
    # This keeps the fine-pitch routes clustered around the connector instead
    # of drawing twelve identical radial spokes across the board.
    usb_escape = [
        [(3.0, 9.5), (5.8, 9.5), (7.0, 10.7), (9.2, 10.7), (10.6, 16.2)],
        [(3.5, 9.5), (5.8, 9.5), (7.2, 10.9), (9.4, 10.9), (10.6, 17.3)],
        [(4.0, 9.5), (6.0, 9.5), (7.4, 11.0), (9.6, 11.0), (10.6, 18.4)],
        [(4.5, 9.5), (6.2, 9.5), (7.5, 11.2), (9.8, 11.2), (10.6, 19.5)],
        [(5.0, 9.5), (6.4, 9.5), (7.6, 11.4), (10.0, 11.4), (10.6, 20.6)],
        [(5.5, 9.5), (6.6, 9.5), (7.8, 11.6), (10.2, 11.6), (10.6, 21.7)],
        [(6.0, 9.5), (6.8, 9.5), (8.0, 11.8), (10.0, 11.8), (10.6, 22.8)],
        [(6.5, 9.5), (7.0, 9.5), (8.2, 12.0), (9.8, 12.0), (10.6, 23.9)],
        [(7.0, 9.5), (7.5, 9.5), (8.4, 12.2), (9.6, 12.2), (10.6, 25.0)],
        [(7.5, 9.5), (8.0, 9.5), (8.6, 12.4), (9.4, 12.4), (10.6, 16.2)],
        [(8.0, 9.5), (8.5, 9.5), (8.8, 12.6), (9.2, 12.6), (10.6, 17.3)],
        [(8.5, 9.5), (9.0, 9.5), (9.0, 12.8), (9.0, 12.8), (10.6, 18.4)],
    ]
    for i, route in enumerate(usb_escape):
        body += _path(route, ap=10 if i % 3 else 20)
    # pads & vias
    body += _flashes(HEADER, ap=16)
    body += _flashes(MOUNT, ap=17)
    body += _flashes(QFN_T + QFN_B, ap=13)
    body += _flashes(QFN_L + QFN_R, ap=14)
    body += _flashes([(16, 20)], ap=18)
    body += _flashes(RC_PADS, ap=15)
    body += _flashes(SENSOR_PADS + SENSOR_AUX, ap=15)
    body += _flashes(LED_ROW + BUTTON_PADS, ap=15)
    body += _flashes(USB_CC, ap=15)
    body += _flashes(USB_FINE, ap=23)
    body += _flashes(USB_SHELL, ap=22)
    body += _flashes(CRYSTAL_PADS + CRYSTAL_LOAD, ap=24)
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
    body += _path([(4, 21), (10, 20), (16, 17)], ap=20)
    body += _path([(7, 6), (18, 6), (24, 9), (32, 9), (38, 7)], ap=20)
    body += _path([(12, 4), (20, 4), (27, 7), (35, 7), (44, 7)])
    body += _flashes(HEADER, ap=16)
    body += _flashes(MOUNT, ap=17)
    body += _flashes(VIAS, ap=12)
    body += _flashes(LED_ROW + BUTTON_PADS, ap=15)
    body += _flashes(SENSOR_PADS + SENSOR_AUX, ap=15)
    body += _flashes([(33.15, 12), (34.85, 12)], ap=15)   # C2 bottom pads
    body += _flashes(TESTPOINTS, ap=11)
    body += _flashes(USB_FINE, ap=23)
    body += _flashes(USB_SHELL, ap=22)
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
    for hx, hy in MOUNT:
        # A quiet, thin keepout cue around the M3 bore. The renderer further
        # reduces its opacity in the bare-board preview.
        body += _circle(hx, hy, 2.25)
    # Keep only the MCU pin-one cue and reference. A full package rectangle
    # overwhelms the routed board at preview scale.
    body += _flashes([(10.4, 25.6)], ap=11)
    # Small sensor and regulator corner marks preserve orientation without a
    # bright enclosing box.
    body += _path([(26.5, 8.25), (27.25, 8.25)], ap=10)
    body += _path([(22.8, 33.1), (23.55, 33.1)], ap=10)
    body += _path([(41.8, 23.1), (42.55, 23.1)], ap=10)
    # MCU and sensor labels remain outside their outlines for clean reading.
    body += _silk_label_centered("U1", 16, 12.0, .95)
    body += _silk_label_centered("U2", 28.0, 12.6, .78)
    body += _silk_label_centered("LDO", 29.25, 14.25, .64)
    # Crystal can outline is deliberately partial and kept outside the body.
    body += _path([(23.2, 26.5), (24.0, 26.5)], ap=10)
    body += _path([(26.0, 28.7), (26.8, 28.7)], ap=10)
    # Keep the crystal reference below the can's lower edge.
    body += _silk_label_centered("Y1", 25, 30.1, .68)
    for i, (px, py) in enumerate(PASSIVES):
        ref = f"R{i + 1}" if i < 3 else f"C{i - 2}"
        body += _silk_label_centered(ref, px, py + 1.35, .68)
        # A short end marker indicates the component envelope without a box.
        body += _path([(px - 1.7, py - .95), (px - 1.1, py - .95)], ap=10)
    # LED row and tactile switch are separate, readable lower-right blocks.
    for i, (lx, ly) in enumerate(LED_ROW):
        body += _silk_label_centered(f"D{i + 1}", lx, ly - 1.35, .60)
    for i, (sx, sy) in enumerate(BUTTON_CENTERS, 1):
        # Four short corner marks retain the 6 mm package orientation while
        # leaving the metal frame visible in the bare-board renderer.
        for x0, y0, x1, y1 in (
            (sx - 3.0, sy - 3.0, sx - 2.25, sy - 3.0),
            (sx + 2.25, sy - 3.0, sx + 3.0, sy - 3.0),
            (sx - 3.0, sy + 3.0, sx - 2.25, sy + 3.0),
            (sx + 2.25, sy + 3.0, sx + 3.0, sy + 3.0),
        ):
            body += _path([(x0, y0), (x1, y1)], ap=10)
        body += _silk_label_centered(f"SW{i}", sx, sy + 3.65, .60)
    for i, cy in enumerate((7.0, 12.0), 1):
        body += _rect(10.7, cy - .7, 14.5, cy + .7)
        body += _silk_label_centered(f"CC{i}", 12.6, cy + .9, .52)
    # Receptacle side marks and reference identify the connector without a
    # heavy enclosing rectangle.
    body += _path([(1.6, 4.6), (2.35, 4.6)], ap=10)
    body += _path([(1.6, 14.4), (2.35, 14.4)], ap=10)
    body += _silk_label_centered("USB-C", 4.5, 3.6, .58)
    body += _path([(21.8, 29.1), (22.5, 29.1)], ap=10)
    body += _path([(27.5, 30.9), (28.2, 30.9)], ap=10)
    # Header pin labels and the pin-one marker carry the connector context.
    body += _rect(7.4, 35.05, 8.15, 35.8)
    pin_labels = ["3V3", "GND", "TX", "RX", "SCL", "SDA", "5V", "GND"]
    for (hx, _), label in zip(HEADER, pin_labels):
        body += _silk_label_centered(label, hx, 33.0, .54)
    body += _silk_text("SENSOR-01", 8.0, 38.45, size=.72)
    body += _silk_text("REV B", 25.8, 38.45, size=.62)
    body += _silk_text("2026-12", 35.5, 38.45, size=.62)
    body += _silk_label_centered("TP1", 24, 31.0, .62)
    body += _silk_label_centered("TP2", 43, 25.7, .62)
    return body


def board_files(broken: bool = False) -> dict[str, str]:
    silk_ap = "%ADD10C,0.150*%\n%ADD11C,0.600*%"
    top_cu_body = _top_copper_spacing_fixture()
    if broken:
        # One deliberately isolated 0.05 mm copper gap for DRC regression.
        # The bad sample retains its original four hard failures and adds this
        # advisory-only geometry defect.
        top_cu_body += _flashes([(25.0, 5.0), (25.55, 5.0)], 30)
    files = {
        "sample-TopLayer.GTL": _gerber(
            "Copper,L1,Top", top_cu_body, APERTURES_SAFE),
        "sample-BottomLayer.GBL": _gerber(
            "Copper,L2,Bot", _bottom_copper_spacing_fixture(), APERTURES_SAFE),
        "sample-TopSolderMask.GTS": _gerber(
            "Soldermask,Top",
            _flashes(HEADER, 16) + _flashes(QFN_T + QFN_B, 13)
            + _flashes(QFN_L + QFN_R, 14) + _flashes(RC_PADS, 15)
            + _flashes(SENSOR_PADS + SENSOR_AUX, 15) + _flashes(LED_ROW + BUTTON_PADS, 15)
            + _flashes(USB_CC, 15)
            + _flashes(TESTPOINTS, 11)
            + _flashes(FIDUCIALS, 11) + _flashes(USB_FINE, 23)
            + _flashes(USB_SHELL, 22) + _flashes(CRYSTAL_PADS + CRYSTAL_LOAD, 24)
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
            + _flashes(RC_PADS, 15) + _flashes(SENSOR_PADS + SENSOR_AUX, 15)
            + _flashes(LED_ROW + BUTTON_PADS, 15) + _flashes(USB_CC, 15)
            + _flashes(USB_FINE, 23) + _flashes(CRYSTAL_PADS + CRYSTAL_LOAD, 24), APERTURES),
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

# Rich bare-board preview sample used by ``build``.  The compact GOOD_* constants
# above remain exported for parser/unit tests and backwards compatibility.
# These rows intentionally mirror the same 50 × 40 mm copper geometry while
# giving the canvas preview enough real-world component variety to read as a
# small development board.
RICH_GOOD_BOM = """Designator,Quantity,Value,Footprint,LCSC Part #
U1,1,STM32F103C8T6,QFN-48_7x7,C8734
U2,1,BME280,LGA-8_2.5x2.5,C92489
U3,1,AMS1117-3.3,SOT-223,C6186
Y1,1,8MHz,Crystal_5032,C9002
USB1,1,USB-C 16P,USB-C-16P,C165948
D1,1,RED,LED_0603,C2286
D2,1,GREEN,LED_0603,C2297
D3,1,BLUE,LED_0603,C99180
SW1,1,BOOT,Button_6x6,C318884
SW2,1,RESET,Button_6x6,C318884
J1,1,1x8,PinHeader_1x08_P2.54mm,C2765186
L1,1,4.7uH,Inductor_5x5mm,C40898
R1,1,10k,R0603,C25804
R2,1,10k,R0603,C25804
R3,1,1k,R0603,C25201
R4,1,1k,R0603,C25201
R5,1,100,R0603,C22775
R6,1,100,R0603,C22775
R7,1,4.7k,R0805,C17762
R8,1,4.7k,R0805,C17762
C1,1,100nF,C0603,C14663
C2,1,100nF,C0603,C14663
C3,1,1uF,C0603,C15849
C4,1,1uF,C0603,C15849
C5,1,10uF,C0805,C1705
C6,1,10uF,C0805,C1705
C7,1,22pF,C0603,C1653
C8,1,22pF,C0603,C1653
C9,1,100nF,C0603,C14663
C10,1,100nF,C0603,C14663
C11,1,4.7uF,C0805,C1705
C12,1,4.7uF,C0805,C1705
"""

RICH_GOOD_CPL = """Designator,Mid X,Mid Y,Layer,Rotation
U1,16,20,Top,0
U2,27.75,9.5,Top,0
U3,10,17,Top,0
Y1,25,28,Top,0
USB1,4.5,10.5,Top,270
D1,37.5,12,Top,0
D2,40.5,12,Top,0
D3,43.5,12,Top,0
SW1,33,6,Top,0
SW2,41,6,Top,0
J1,17,36,Top,0
L1,28,34,Top,90
R1,31,34,Top,0
R2,35,34,Top,0
R3,39,34,Top,0
R4,31,30,Top,0
R5,35,30,Top,0
R6,39,30,Top,0
R7,31,26,Top,0
R8,35,26,Top,0
C1,39,26,Top,0
C2,31,22,Bottom,0
C3,35,22,Top,0
C4,39,22,Top,0
C5,31,18,Top,0
C6,35,18,Top,0
C7,39,18,Top,0
C8,31,14,Top,0
C9,35,14,Top,0
C10,39,14,Top,0
C11,28,30,Top,0
C12,28,26,Top,0
"""

# Same assembly population with the original four intentional defects used by
# the bad-board demo: missing outline, undersized drill, duplicate BOM refdes,
# and a CPL-only refdes.  Keeping all other rows makes the broken screenshot
# useful for comparing the placement metadata and bare-board views.
RICH_BROKEN_BOM = (RICH_GOOD_BOM
                   .replace("R1,1,10k,R0603,C25804", "R1,2,10k,R0603,")
                   + "U1,1,STM32F103C8T6,QFN-48_7x7,C8734\n")
RICH_BROKEN_CPL = (RICH_GOOD_CPL
                   .replace("R2,35,34,Top,0", "R2,35,34,Top,")
                   + "D9,44,20,Top,0\n")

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
            ("sample_good", False, RICH_GOOD_BOM, RICH_GOOD_CPL),
            ("sample_broken", True, RICH_BROKEN_BOM, RICH_BROKEN_CPL)):
        zip_path = os.path.join(out_dir, f"{name}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for fname, content in board_files(broken).items():
                zf.writestr(fname, content)
        bom_path = os.path.join(out_dir, f"{name}_bom.csv")
        cpl_path = os.path.join(out_dir, f"{name}_cpl.csv")
        with open(bom_path, "w", encoding="utf-8") as fh:
            fh.write(bom)
        with open(cpl_path, "w", encoding="utf-8") as fh:
            fh.write(cpl)
        paths[name] = zip_path
        paths[name + "_bom"] = bom_path
        paths[name + "_cpl"] = cpl_path
    return paths


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(
        os.path.abspath(__file__))
    for p in build(out).values():
        print(p)
