"""Excellon drill file parsing (tool table, hole count, slots)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class DrillInfo:
    filename: str
    units: str | None = None
    tools: dict[int, float] = field(default_factory=dict)      # tool -> diameter mm
    used_tools: dict[int, int] = field(default_factory=dict)   # tool -> hole count
    hole_count: int = 0
    slot_count: int = 0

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
_SELECT_RE = re.compile(r"^T(\d+)\s*$", re.M)


def parse_drill(filename: str, text: str) -> DrillInfo:
    info = DrillInfo(filename=filename)
    upper = text.upper()
    if "METRIC" in upper[:4000]:
        info.units = "mm"
    elif "INCH" in upper[:4000]:
        info.units = "inch"
    scale = 25.4 if info.units == "inch" else 1.0

    for m in _TOOL_RE.finditer(text):
        try:
            info.tools[int(m.group(1))] = float(m.group(2)) * scale
        except ValueError:
            pass

    current: int | None = None
    in_body = False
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
        elif re.search(r"X-?[\d.]+Y-?[\d.]+", line) or \
                re.fullmatch(r"[XY]-?[\d.]+", line):
            info.hole_count += 1
            info.used_tools[current] = info.used_tools.get(current, 0) + 1
    return info
