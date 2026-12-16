"""Excellon drill file parsing (tool table, holes with positions, slots)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_HOLES = 100_000


@dataclass
class DrillInfo:
    filename: str
    units: str | None = None
    tools: dict[int, float] = field(default_factory=dict)      # tool -> diameter mm
    used_tools: dict[int, int] = field(default_factory=dict)   # tool -> hole count
    hole_count: int = 0
    slot_count: int = 0
    # (x_mm, y_mm, diameter_mm); slots store both endpoints as two entries
    # flagged by diameter only — position checks use the endpoints.
    holes: list[tuple[float, float, float]] = field(default_factory=list)

    @property
    def used_diameters(self) -> list[float]:
        return sorted(self.tools[t] for t in self.used_tools if t in self.tools)

    @property
    def min_diameter(self) -> float | None:
        d = self.used_diameters
        return d[0] if d else None

    @property
    def max_diameter(self) -> float | None:
        d = self.used_diameters
        return d[-1] if d else None


_TOOL_RE = re.compile(r"^T(\d+)(?:F\d+S\d+)?C([\d.]+)", re.M)
_COORD_PAIR_RE = re.compile(r"X(-?[\d.]+)Y(-?[\d.]+)")
_X_RE = re.compile(r"X(-?[\d.]+)")
_Y_RE = re.compile(r"Y(-?[\d.]+)")


def _format_spec(text: str) -> tuple[int, int, bool]:
    """Return (integer digits, decimal digits, trailing-zero omission)."""
    head = text[:4000]
    m = re.search(r"FILE_FORMAT\s*=\s*(\d+)\s*[:.]\s*(\d+)", head, re.I)
    if m:
        return int(m.group(1)), int(m.group(2)), False
    m = re.search(r"(METRIC|INCH)[^\n]*?(\d+)\.(\d+)", head, re.I)
    if m:
        line = m.group(0).upper()
        return len(m.group(2)), len(m.group(3)), ",TZ" in line or " TZ" in line
    # Common defaults: metric 3.3 / inch 2.4 with leading zeros kept.
    if re.search(r"\bINCH\b", head, re.I):
        return 2, 4, False
    return 3, 3, False


def parse_drill(filename: str, text: str) -> DrillInfo:
    info = DrillInfo(filename=filename)
    upper = text.upper()
    if "METRIC" in upper[:4000]:
        info.units = "mm"
    elif "INCH" in upper[:4000]:
        info.units = "inch"
    scale = 25.4 if info.units == "inch" else 1.0
    int_d, dec_d, tz = _format_spec(text)

    def coord(raw: str) -> float:
        if "." in raw:
            return float(raw) * scale
        sign = -1.0 if raw.startswith("-") else 1.0
        digits = raw.lstrip("-")
        if tz:      # trailing zeros omitted: pad on the right
            digits = digits.ljust(int_d + dec_d, "0")
        digits = digits.rjust(int_d + dec_d, "0")
        return sign * (int(digits[:int_d] or 0)
                       + int(digits[int_d:] or 0) / 10 ** dec_d) * scale

    for m in _TOOL_RE.finditer(text):
        try:
            info.tools[int(m.group(1))] = float(m.group(2)) * scale
        except ValueError:
            pass

    current: int | None = None
    in_body = False
    last_x = last_y = None

    def add_hole(x, y):
        if x is None or y is None:
            return
        if len(info.holes) < MAX_HOLES:
            info.holes.append((x, y, info.tools.get(current, 0.0)))

    for raw in text.splitlines():
        line = raw.strip().upper()
        if line in ("%", "G90", "G05") or line.startswith("G90"):
            in_body = True
            continue
        if line.startswith("M30") or line == "M02":
            break
        sel = re.fullmatch(r"T(\d+)", line)
        if sel:
            current = int(sel.group(1))
            in_body = True
            continue
        if not in_body or current is None:
            continue
        if "G85" in line:  # slot: X..Y..G85X..Y..
            info.slot_count += 1
            info.hole_count += 1
            info.used_tools[current] = info.used_tools.get(current, 0) + 1
            for xm, ym in _COORD_PAIR_RE.findall(line):
                last_x, last_y = coord(xm), coord(ym)
                add_hole(last_x, last_y)
        elif _COORD_PAIR_RE.search(line) or \
                re.fullmatch(r"(?:G0?8[125])?[XY]-?[\d.]+", line):
            info.hole_count += 1
            info.used_tools[current] = info.used_tools.get(current, 0) + 1
            xm = _X_RE.search(line)
            ym = _Y_RE.search(line)
            if xm:
                last_x = coord(xm.group(1))
            if ym:
                last_y = coord(ym.group(1))
            add_hole(last_x, last_y)
    return info
