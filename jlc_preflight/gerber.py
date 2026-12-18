"""Minimal Gerber (RS-274X) parsing: header, apertures, bbox, geometry.

Geometry (draw segments, flashes, region polygons) is retained in a
simplified form for edge-clearance checks; arcs are approximated by their
endpoints. This is still not a production Gerber renderer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Layer kinds
TOP_CU, BOT_CU, INNER_CU = "top_copper", "bottom_copper", "inner_copper"
TOP_MASK, BOT_MASK = "top_mask", "bottom_mask"
TOP_SILK, BOT_SILK = "top_silk", "bottom_silk"
TOP_PASTE, BOT_PASTE = "top_paste", "bottom_paste"
OUTLINE, DRILL, OTHER, IGNORE = "outline", "drill", "other", "ignore"

LAYER_LABELS = {
    TOP_CU: "顶层铜箔", BOT_CU: "底层铜箔", INNER_CU: "内层铜箔",
    TOP_MASK: "顶层阻焊", BOT_MASK: "底层阻焊",
    TOP_SILK: "顶层丝印", BOT_SILK: "底层丝印",
    TOP_PASTE: "顶层钢网", BOT_PASTE: "底层钢网",
    OUTLINE: "板框/外形", DRILL: "钻孔", OTHER: "未识别",
    IGNORE: "忽略",
}

_EXT_MAP = {
    ".gtl": TOP_CU, ".gbl": BOT_CU,
    ".gts": TOP_MASK, ".gbs": BOT_MASK,
    ".gto": TOP_SILK, ".gbo": BOT_SILK,
    ".gtp": TOP_PASTE, ".gbp": BOT_PASTE,
    ".gko": OUTLINE, ".gm1": OUTLINE, ".gml": OUTLINE, ".gmb": OUTLINE,
    ".drl": DRILL, ".xln": DRILL, ".exc": DRILL, ".nc": DRILL,
}

def _x2_layer(ff: str) -> str | None:
    """Map a %TF.FileFunction value to a layer kind, component-wise.

    Handles e.g. Copper,L1,Top / Copper,L2,Inr / Copper,L4,Bot,
    Soldermask,Top, Legend,Bot, Paste,Top, Profile,NP, Plated,1,4,PTH.
    """
    parts = [p.strip() for p in ff.lower().split(",")]
    if not parts:
        return None
    head, rest = parts[0], parts[1:]
    side = "top" if "top" in rest else "bot" if "bot" in rest else None
    if head == "copper":
        if side == "top" or rest[:1] == ["l1"]:
            return TOP_CU
        if side == "bot":
            return BOT_CU
        return INNER_CU
    if head == "soldermask":
        return TOP_MASK if side == "top" else BOT_MASK if side else None
    if head == "legend":
        return TOP_SILK if side == "top" else BOT_SILK if side else None
    if head == "paste":
        return TOP_PASTE if side == "top" else BOT_PASTE if side else None
    if head in ("profile", "boardoutline"):
        return OUTLINE
    if head in ("plated", "nonplated"):
        return DRILL
    return None


_NAME_RULES = [
    (r"f[_-]?silkscreen|top.*(silk|legend)|silk.*top|顶层丝印|顶层字符", TOP_SILK),
    (r"b[_-]?silkscreen|bot(tom)?.*(silk|legend)|silk.*bot|底层丝印|底层字符", BOT_SILK),
    (r"f[_-]?paste|top.*(paste|stencil)|paste.*top|顶层钢网|顶层锡膏|顶层焊盘", TOP_PASTE),
    (r"b[_-]?paste|bot(tom)?.*(paste|stencil)|paste.*bot|底层钢网|底层锡膏|底层焊盘", BOT_PASTE),
    (r"f[_-]?mask|top.*(mask|solder)|mask.*top|顶层阻焊|顶层防焊", TOP_MASK),
    (r"b[_-]?mask|bot(tom)?.*(mask|solder)|mask.*bot|底层阻焊|底层防焊", BOT_MASK),
    (r"outline|board.?shape|profile|edge.?cuts?|板框|外形|边框|机械层", OUTLINE),
    (r"drill|钻孔", DRILL),
    (r"f[_-]?cu\b|top.*(layer|copper|cu)|顶层(线路|铜|走线)?|toplayer", TOP_CU),
    (r"b[_-]?cu\b|bot(tom)?.*(layer|copper|cu)|底层(线路|铜|走线)?|bottomlayer", BOT_CU),
    (r"in\d+[_-]?cu\b|inner|mid.*layer|内层", INNER_CU),
]


GERBER_EXTS = frozenset(_EXT_MAP) | {".gbr", ".ger", ".pho", ".art", ".cmp",
                                     ".sol", ".stc", ".sts", ".plc", ".pls"}


def identify_layer(filename: str, text_head: str = "") -> str:
    """Identify a file's layer from X2 attributes, extension, then name."""
    m = re.search(r"%TF\.FileFunction,([^*%]+)\*%", text_head, re.I)
    if m:
        kind = _x2_layer(m.group(1).strip())
        if kind:
            return kind
    lower = filename.lower()
    for ext, kind in _EXT_MAP.items():
        if lower.endswith(ext):
            return kind
    m = re.search(r"\.g(\d+)$", lower)          # .g1 .g2 ... inner copper
    if m and int(m.group(1)) >= 1:
        return INNER_CU
    if re.search(r"\.gl\d+$", lower):            # .gl2 inner copper
        return INNER_CU
    if re.search(r"\.(gpt|gpb)$", lower):        # Altium paste variants
        return TOP_PASTE if lower.endswith(".gpt") else BOT_PASTE
    base = re.split(r"[/\\]", lower)[-1]
    for pattern, kind in _NAME_RULES:
        if re.search(pattern, base):
            return kind
    return OTHER


def looks_like_drill(text_head: str) -> bool:
    head = text_head[:4000]
    return bool(re.search(r"(^|\n)M48\b", head)) or \
        ";FILE_FORMAT" in head or "EXCELLON" in head.upper()


def looks_like_gerber(text_head: str) -> bool:
    head = text_head[:4000]
    if "%FS" in head or "%MO" in head or "%TF" in head or "%ADD" in head:
        return True
    return bool(re.search(r"(^|\n)G0?[123]\b", head)) and "D01" in head


MAX_GEOMETRY = 60_000   # retained elements per file (checks stay fast)


@dataclass
class GerberInfo:
    filename: str
    layer: str = OTHER
    units: str | None = None            # "mm" | "inch"
    fmt: tuple[int, int] | None = None  # (integer digits, decimal digits) X
    bbox: tuple[float, float, float, float] | None = None  # mm: xmin,ymin,xmax,ymax
    min_draw_aperture_mm: float | None = None  # smallest circular aperture used for D01 draws
    aperture_count: int = 0
    draw_count: int = 0
    flash_count: int = 0
    has_x2: bool = False
    # Simplified geometry in mm:
    #   ("seg", x1, y1, x2, y2, width)        D01 draw with aperture width
    #   ("flash", x, y, w, h, shape)          D03 flash (C/R/O/P approx)
    #   ("region", ((x, y), ...))             G36/G37 filled polygon
    geometry: list = field(default_factory=list)
    geometry_truncated: bool = False

    @property
    def width_mm(self) -> float | None:
        return None if not self.bbox else self.bbox[2] - self.bbox[0]

    @property
    def height_mm(self) -> float | None:
        return None if not self.bbox else self.bbox[3] - self.bbox[1]


_FS_RE = re.compile(r"%FS([LT])[AI]X(\d)(\d)Y(\d)(\d)\*%")
_MO_RE = re.compile(r"%MO(MM|IN)\*%")
_AP_RE = re.compile(r"%ADD(\d+)([A-Za-z][\w.]*)(?:,([^*%]*))?\*%")
_COORD_RE = re.compile(
    r"(?:X(-?\d+(?:\.\d+)?))?(?:Y(-?\d+(?:\.\d+)?))?"
    r"(?:I-?\d+(?:\.\d+)?)?(?:J-?\d+(?:\.\d+)?)?D0([123])\*")
_DCODE_RE = re.compile(r"(?:^|\*)D(\d+)\*")


class _ModalMatch:
    """Stand-in for a regex match for modal (operation-less) coord blocks."""

    def __init__(self, x, y, op):
        self._g = (None, x, y, op)

    def group(self, i):
        return self._g[i]


def parse_gerber(filename: str, text: str) -> GerberInfo:
    info = GerberInfo(filename=filename)
    info.layer = identify_layer(filename, text[:8000])
    info.has_x2 = "%TF." in text[:8000]

    m = _MO_RE.search(text)
    if m:
        info.units = "mm" if m.group(1) == "MM" else "inch"
    m = _FS_RE.search(text)
    zero_omit = "L"          # L = omit leading zeros (the common case)
    if m:
        zero_omit = m.group(1)
        info.fmt = (int(m.group(2)), int(m.group(3)))
    scale = 25.4 if info.units == "inch" else 1.0
    dec = info.fmt[1] if info.fmt else 6

    int_digits = info.fmt[0] if info.fmt else 4

    def coord(raw: str) -> float:
        if "." in raw:
            return float(raw) * scale
        sign = -1.0 if raw.startswith("-") else 1.0
        digits = raw.lstrip("-")
        if zero_omit == "T":      # trailing zeros omitted: pad on the right
            digits = digits.ljust(int_digits + dec, "0")
        if dec == 0:
            return sign * int(digits or 0) * scale
        digits = digits.rjust(dec + 1, "0")
        return sign * (int(digits[:-dec] or 0)
                       + int(digits[-dec:]) / 10 ** dec) * scale

    # aperture code -> (shape, width_mm, height_mm); macros approximated
    apertures: dict[int, tuple[str, float, float]] = {}
    for am in _AP_RE.finditer(text):
        shape = am.group(2).upper()[:1]
        params = []
        for p in (am.group(3) or "").split("X"):
            try:
                params.append(float(p) * scale)
            except ValueError:
                params.append(0.0)
        if shape in ("R", "O") and len(params) >= 2:
            w, h = params[0], params[1]
        elif params:
            w = h = params[0]
        else:
            w = h = 0.0
        apertures[int(am.group(1))] = (shape, w, h)
    info.aperture_count = len(apertures)

    current_ap: int | None = None
    modal_op: str | None = None
    xs: list[float] = []
    ys: list[float] = []
    cur_x = cur_y = None
    in_region = False
    region_pts: list[tuple[float, float]] = []

    def add_geom(item):
        if len(info.geometry) < MAX_GEOMETRY:
            info.geometry.append(item)
        else:
            info.geometry_truncated = True

    # Walk blocks in order so aperture selection applies to following draws.
    for block in text.split("*"):
        block = block.strip().strip("%").strip().splitlines()[-1].strip() \
            if block.strip() else ""
        if not block:
            continue
        if block in ("G36", "G036"):
            in_region = True
            region_pts = []
            continue
        if block in ("G37", "G037"):
            if in_region and len(region_pts) >= 3:
                add_geom(("region", tuple(region_pts)))
            in_region = False
            region_pts = []
            continue
        dm = re.fullmatch(r"(?:G54|G55|G56)?D(\d+)", block)
        if dm and int(dm.group(1)) >= 10:
            current_ap = int(dm.group(1))
            continue
        cm = _COORD_RE.search(block + "*")
        if not cm:
            mm = re.fullmatch(
                r"(?:G0?[123])?(?:X(-?\d+(?:\.\d+)?))?(?:Y(-?\d+(?:\.\d+)?))?",
                block)
            if mm and (mm.group(1) or mm.group(2)) and modal_op:
                cm = _ModalMatch(mm.group(1), mm.group(2), modal_op)
        if cm and (cm.group(1) or cm.group(2)):
            modal_op = cm.group(3)
            nx = coord(cm.group(1)) if cm.group(1) else cur_x
            ny = coord(cm.group(2)) if cm.group(2) else cur_y
            if cm.group(1):
                xs.append(nx)
            if cm.group(2):
                ys.append(ny)
            op = cm.group(3)
            shape, aw, ah = apertures.get(current_ap, ("C", 0.0, 0.0))
            if op == "1":
                info.draw_count += 1
                if shape == "C" and aw:
                    if info.min_draw_aperture_mm is None or \
                            aw < info.min_draw_aperture_mm:
                        info.min_draw_aperture_mm = aw
                if in_region:
                    if nx is not None and ny is not None:
                        region_pts.append((nx, ny))
                elif None not in (cur_x, cur_y, nx, ny):
                    add_geom(("seg", cur_x, cur_y, nx, ny,
                              aw if aw else 0.1))
            elif op == "2":
                if in_region and nx is not None and ny is not None:
                    if region_pts and len(region_pts) >= 3:
                        add_geom(("region", tuple(region_pts)))
                    region_pts = [(nx, ny)]
            elif op == "3":
                info.flash_count += 1
                if nx is not None and ny is not None:
                    add_geom(("flash", nx, ny, aw or 0.5, ah or aw or 0.5,
                              shape))
            if nx is not None:
                cur_x = nx
            if ny is not None:
                cur_y = ny
    if in_region and len(region_pts) >= 3:
        add_geom(("region", tuple(region_pts)))
    if xs and ys:
        info.bbox = (min(xs), min(ys), max(xs), max(ys))
    return info
