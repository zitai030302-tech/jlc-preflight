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
    # ``tool_types`` is intentionally per tool because Excellon files usually
    # put plated and non-plated holes in separate files.  A tool can also be
    # used for slots, in which case ``slot_tools`` identifies that usage.
    # Values are the Chinese labels used by the viewer API.
    tool_types: dict[int, str] = field(default_factory=dict)
    slot_tools: dict[int, int] = field(default_factory=dict)
    plated: bool | None = None
    hole_count: int = 0
    slot_count: int = 0
    # (x_mm, y_mm, diameter_mm); slots store both endpoints as two entries
    # flagged by diameter only — position checks use the endpoints.
    holes: list[tuple[float, float, float]] = field(default_factory=list)
    # (x1_mm, y1_mm, x2_mm, y2_mm, diameter_mm) for G85 routed slots.
    # Kept separately from ``holes`` so callers can report true slot lengths.
    slots: list[tuple[float, float, float, float, float]] = field(default_factory=list)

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

    @property
    def drill_chart(self) -> list[dict]:
        """Return a stable, viewer-friendly chart for this file.

        A tool that appears in both normal and slot operations is emitted as
        two rows so the count and type remain truthful.
        """
        rows: list[dict] = []
        for tool in sorted(self.used_tools):
            count = int(self.used_tools.get(tool, 0))
            diameter = self.tools.get(tool, 0.0)
            slot_count = int(self.slot_tools.get(tool, 0))
            normal_count = max(0, count - slot_count)
            kind = self.tool_types.get(tool)
            if normal_count:
                if kind == "槽孔":
                    kind = None
                rows.append({"tool": tool, "diameter_mm": diameter,
                             "diameter": diameter, "count": normal_count,
                             "type": kind or ("金属化" if self.plated is not False else "非金属化")})
            if slot_count:
                rows.append({"tool": tool, "diameter_mm": diameter,
                             "diameter": diameter, "count": slot_count, "type": "槽孔"})
        return rows

    @property
    def type(self) -> str:
        """Best-effort file-level type for integrations and table renderers."""
        if self.slot_count and not (self.hole_count - self.slot_count):
            return "槽孔"
        return "非金属化" if self.plated is False else "金属化"


def aggregate_drill_chart(drills: list[DrillInfo] | tuple[DrillInfo, ...]) -> list[dict]:
    """Aggregate drill tools across PTH/NPTH Excellon files.

    Tool numbers are local to each Excellon file, so aggregation keys by
    diameter and type.  This is what a manufacturer-facing chart needs and
    avoids conflating ``T1`` from a plated file with ``T1`` from NPTH.
    """
    grouped: dict[tuple[float, str], dict] = {}
    for info in drills:
        for row in info.drill_chart:
            dia = float(row.get("diameter_mm", 0.0))
            typ = str(row.get("type") or "金属化")
            key = (round(dia, 6), typ)
            item = grouped.setdefault(key, {
                "tool": row.get("tool"), "diameter_mm": dia,
                "diameter": dia,
                "count": 0, "type": typ,
            })
            item["count"] += int(row.get("count", 0))
    rows = list(grouped.values())
    rows.sort(key=lambda x: (float(x["diameter_mm"]), str(x["type"]), int(x.get("tool") or 0)))
    return rows


# Alias with a concise name for callers that already have one file.
drill_chart = aggregate_drill_chart


def measure_points(a: tuple[float, float] | list[float],
                   b: tuple[float, float] | list[float]) -> dict[str, float]:
    """Measure two board coordinates in mm, mil, and axis deltas.

    Keeping this tiny calculation in Python lets tests and non-browser
    clients verify the same values as the offline viewer.
    """
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    dx, dy = bx - ax, by - ay
    distance = (dx * dx + dy * dy) ** 0.5
    return {"dx_mm": dx, "dy_mm": dy, "distance_mm": distance,
            "distance_mil": distance / 0.0254}


# Friendly aliases used by integrations and older prototypes.
measure_distance = measure_points


def mirror_point(point: tuple[float, float] | list[float],
                 board_width_mm: float,
                 origin_x_mm: float = 0.0) -> tuple[float, float]:
    """Mirror a board point horizontally for the bottom-view canvas."""
    x, y = float(point[0]), float(point[1])
    return (origin_x_mm + float(board_width_mm) - (x - origin_x_mm), y)


bottom_mirror_transform = mirror_point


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
    # Plating is commonly encoded in the filename, Excellon comments, or an
    # X2-like attribute.  Check non-plated first because it also contains the
    # word ``PLATED``.
    if re.search(r"(?:NPTH|NON[ _-]?PLATED|NONPLATED|TYPE\s*=\s*NP)",
                 filename + "\n" + upper, re.I):
        info.plated = False
    elif re.search(r"(?:PTH|TYPE\s*=\s*PLATED|\bPLATED\b)",
                   filename + "\n" + upper, re.I):
        info.plated = True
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
    section_plated: bool | None = info.plated
    in_body = False
    last_x = last_y = None

    def add_hole(x, y):
        if x is None or y is None:
            return
        if len(info.holes) < MAX_HOLES:
            info.holes.append((x, y, info.tools.get(current, 0.0)))

    for raw in text.splitlines():
        line = raw.strip().upper()
        if re.search(r"(?:NPTH|NON[ _-]?PLATED|NONPLATED|TYPE\s*=\s*NP)", line):
            section_plated = False
            if info.plated is None:
                info.plated = False
            continue
        if re.search(r"(?:TYPE\s*=\s*PLATED|\bPLATED\b)", line):
            section_plated = True
            if info.plated is None:
                info.plated = True
            continue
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
            info.slot_tools[current] = info.slot_tools.get(current, 0) + 1
            info.tool_types[current] = "槽孔"
            info.used_tools[current] = info.used_tools.get(current, 0) + 1
            points = []
            for xm, ym in _COORD_PAIR_RE.findall(line):
                last_x, last_y = coord(xm), coord(ym)
                points.append((last_x, last_y))
                add_hole(last_x, last_y)
            if len(points) >= 2 and len(info.slots) < MAX_HOLES:
                (x1, y1), (x2, y2) = points[0], points[-1]
                info.slots.append((x1, y1, x2, y2,
                                   info.tools.get(current, 0.0)))
        elif _COORD_PAIR_RE.search(line) or \
                re.fullmatch(r"(?:G0?8[125])?[XY]-?[\d.]+", line):
            info.hole_count += 1
            info.used_tools[current] = info.used_tools.get(current, 0) + 1
            if current not in info.tool_types or info.tool_types[current] == "金属化":
                info.tool_types[current] = "非金属化" if section_plated is False else "金属化"
            xm = _X_RE.search(line)
            ym = _Y_RE.search(line)
            if xm:
                last_x = coord(xm.group(1))
            if ym:
                last_y = coord(ym.group(1))
            add_hole(last_x, last_y)
    return info
