"""Small, local-only helpers for placement reports.

The web preview has its own canvas renderer, while this module contains the
shared footprint vocabulary used by the CLI.  Classification is deliberately
conservative.  An unknown package is reported as ``generic`` and never causes
an input file to fail validation.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any


# Keep these names stable.  They are also useful keys for JSON consumers and
# are intentionally ASCII so scripts do not need to localise dictionary keys.
COMPONENT_TYPES = (
    "qfn", "qfp", "soic", "sot", "resistor", "capacitor", "inductor",
    "electrolytic", "led", "crystal", "usb", "header", "button",
    "sensor", "generic",
)

# Nominal body dimensions used by DFA rectangle checks.  These are visual
# package-size references, separate from courtyard and land-pattern rules.
# Values are millimetres and are intentionally approximate.
PACKAGE_SIZE_TABLE = {
    "0402": (1.0, 0.5), "0603": (1.6, 0.8), "0805": (2.0, 1.25),
    "1206": (3.2, 1.6), "qfn32": (5.0, 5.0), "qfn48": (7.0, 7.0),
    "sot23": (3.0, 1.75), "sot223": (6.5, 3.5), "usb-c": (9.0, 7.5),
}

# DFA geometry is advisory. Keep placement pair generation bounded on large
# CPL files and disclose when the candidate list is sampled.
_DFA_GRID_CELL = 2.0
_DFA_MAX_CANDIDATE_PAIRS = 200_000

# Community-maintained JLC/KiCad-CPL orientation hints.  Values are
# suggestions only and are intentionally conservative.  They describe the
# extra angle commonly needed when a footprint's pin-1/polarity marking does
# not match the JLC SMT library convention.
ORIENTATION_RULES = (
    ("sot-23", (r"sot[-_ ]?23",), 180, "SOT-23 引脚/丝印方向常与贴片库定义相差 180°", "medium"),
    ("sot-223", (r"sot[-_ ]?223",), 180, "SOT-223 大焊盘与 1 脚方向需核对", "medium"),
    ("qfn", (r"\bqfn\b", r"\bdfn\b", r"\blga\b"), 0, "QFN/DFN 依 1 脚圆点核对，经验角度 0°", "low"),
    ("qfp", (r"\bqfp\b", r"\blqfp\b", r"\btqfp\b"), 0, "QFP 依 1 脚标记核对，经验角度 0°", "low"),
    ("soic", (r"\bsoic?\b", r"\bsop\b", r"\bssop\b"), 0, "SOIC 缺口/圆点方向需核对，经验角度 0°", "low"),
    ("usb", (r"usb", r"type[-_ ]?c", r"micro[-_ ]?usb"), 0, "USB 外壳与引脚编号方向需核对", "low"),
    ("led", (r"\bled\b", r"发光", r"指示灯"), 180, "LED 阴极标记与库方向常需核对", "medium"),
    ("diode", (r"diode", r"二极管", r"zener", r"tvs", r"esd"), 180, "二极管阴极线方向需核对", "medium"),
    ("electrolytic", (r"electrolytic", r"电解", r"tantalum", r"钽"), 180, "电解/钽电容正负标记需核对", "medium"),
    ("crystal", (r"crystal", r"xtal", r"晶振"), 0, "晶振无极性但焊盘编号需核对", "low"),
)
# Public alias used by lightweight integrations that only need to inspect the
# community table without running a full report.
ORIENTATION_TABLE = ORIENTATION_RULES


def orientation_recommendation(designator: str = "", footprint: str = "",
                               value: str = "", rotation: object = None) -> dict[str, object] | None:
    """Return a review-only SMT direction suggestion for one placement.

    The table is a community heuristic, never an automatic correction.  The
    caller should display ``confidence`` and ask the user to verify each part
    in the JLC SMT preview.
    """
    blob = " ".join(_norm(x) for x in (designator, footprint, value) if x)
    for package, patterns, angle, reason, confidence in ORIENTATION_RULES:
        if any(re.search(p, blob, re.I) for p in patterns) or (
                package in ("led", "diode") and re.match(r"^d\d", _norm(designator))):
            try:
                current = float(rotation) if rotation is not None and str(rotation).strip() else 0.0
            except (TypeError, ValueError):
                current = 0.0
            return {"designator": str(designator), "footprint": str(footprint),
                    "value": str(value), "package": package,
                    "current_angle": current, "suggested_angle": (current + angle) % 360,
                    "suggested_rotation": (current + angle) % 360,
                    "angle_offset": angle, "confidence": confidence,
                    "reason": reason,
                    "disclaimer": "社区经验值，必须在嘉立创 SMT 预览逐个确认"}
    if re.match(r"^d\d", _norm(designator)):
        try:
            current = float(rotation) if rotation is not None and str(rotation).strip() else 0.0
        except (TypeError, ValueError):
            current = 0.0
        return {"designator": str(designator), "footprint": str(footprint), "value": str(value),
                "package": "diode", "current_angle": current,
                "suggested_angle": (current + 180) % 360, "suggested_rotation": (current + 180) % 360,
                "angle_offset": 180, "confidence": "low",
                "reason": "D 位号通常为二极管/LED，阴极方向需核对",
                "disclaimer": "社区经验值，必须在嘉立创 SMT 预览逐个确认"}
    return None


def orientation_recommendations(records: list[dict[str, object]]) -> list[dict[str, object]]:
    """Build a stable list of orientation review suggestions."""
    out = []
    for row in records:
        item = orientation_recommendation(row.get("designator", ""),
                                          row.get("footprint", ""),
                                          row.get("value", ""),
                                          row.get("rotation"))
        if item:
            out.append(item)
    return out


def orientation_csv(records: list[dict[str, object]] | dict[str, object]) -> str:
    """Serialize review suggestions for an order package CSV."""
    import csv
    import io
    if isinstance(records, dict):
        records = records.get("records", [])
    rows = orientation_recommendations(list(records))
    buf = io.StringIO()
    buf.write("# 免责声明：社区经验值，必须在嘉立创 SMT 预览逐个确认，绝不自动修改原 CPL\n")
    w = csv.writer(buf)
    w.writerow(("Designator", "Footprint", "CurrentAngle", "SuggestedAngle", "Offset", "Confidence", "Reason"))
    for r in rows:
        w.writerow((r["designator"], r["footprint"], r["current_angle"],
                    r["suggested_angle"], r["angle_offset"], r["confidence"], r["reason"]))
    return buf.getvalue()

# Order matters.  A package such as ``LED_0603`` must be an LED rather than a
# resistor, and ``USB-C-16P`` must be recognised before the generic header
# patterns below it.
_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("usb", (r"usb", r"type[-_ ]?c", r"usb-c", r"usb2", r"micro[-_ ]?usb")),
    ("qfn", (r"\bqfn\b", r"\blga\b", r"\bdfn\b", r"\bqfpn\b")),
    ("qfp", (r"\bqfp\b", r"\blqfp\b", r"\btqfp\b", r"\btssop\b")),
    ("soic", (r"\bsoic?\b", r"\bsop\b", r"\bssop\b", r"\bmsop\b")),
    ("sot", (r"\bsot[-_ ]?(?:23|223|323|89)\b", r"\bsot\b", r"\bto-?252\b")),
    ("electrolytic", (r"electrolytic", r"铝电解", r"电解",
                       r"(?:^|[_ -])cp(?:[_ -]|$)", r"(?:^|[_ -])ec(?:[_ -]|$)",
                       r"radial")),
    ("led", (r"\bled\b", r"发光二极管", r"指示灯", r"灯珠")),
    ("crystal", (r"crystal", r"\bxtal\b", r"\bx[12]\b", r"晶振", r"石英")),
    ("inductor", (r"inductor", r"\bind\b", r"\bl\d", r"电感", r"功率电感")),
    ("header", (r"pin[-_ ]?header", r"\bhdr\b", r"header", r"排针", r"排母", r"插针")),
    ("button", (r"button", r"tact", r"switch", r"\bsw\d", r"按键", r"轻触", r"开关")),
    ("sensor", (r"sensor", r"module", r"传感器", r"模块")),
    ("resistor", (r"resistor", r"\br\d", r"\br\s?\d", r"电阻", r"贴片电阻", r"^r?\d{4}$")),
    ("capacitor", (r"capacitor", r"\bc\d", r"\bc\s?\d", r"电容", r"陶瓷电容", r"mlcc", r"^c?\d{4}$")),
)


def _norm(value: Any) -> str:
    return str(value or "").strip().lower().replace("μ", "u")


def classify_footprint(footprint: str = "", value: str = "",
                       designator: str = "") -> str:
    """Return a stable component type for a BOM/CPL part.

    Footprint text is preferred, then value and designator provide useful
    hints for terse exports such as ``R0603`` or ``C0805``.  Chinese package
    names and common 立创EDA spellings are accepted.
    """
    fp = _norm(footprint)
    val = _norm(value)
    des = _norm(designator)
    blob = " ".join(x for x in (fp, val, des) if x)
    # LGA is shared by small MEMS sensors and larger logic packages.  A
    # sensor value or reference should take precedence so the bare-board preview
    # uses the compact 2.5 mm sensor treatment instead of a QFN body.
    if re.search(r"(?:bme\d+|bmp\d+|mpu\d+|icm\d+|lis\d+|sensor|module|传感器|模块)", blob, re.I):
        return "sensor"
    # Explicit refdes hints avoid matching a value such as "R0603" as an
    # unknown package and make BOMs with no footprint useful.
    if des:
        if re.match(r"^r\d", des):
            ref_hint = "resistor"
        elif re.match(r"^c\d", des):
            ref_hint = "capacitor"
        elif re.match(r"^l\d", des):
            ref_hint = "inductor"
        elif re.match(r"^d\d", des):
            # A D refdes can also be a plain diode.  Colour names and LED
            # wording are useful enough hints for a product-photo style
            # preview when the footprint column is terse or missing.
            ref_hint = ("led" if re.search(
                r"led|red|green|blue|yellow|white|红|绿|蓝|黄|白|发光|指示",
                blob, re.I) else "generic")
        else:
            ref_hint = ""
    else:
        ref_hint = ""
    # Check package/value semantics before the broad refdes fallback.
    for kind, patterns in _PATTERNS:
        if any(re.search(p, blob, re.I) for p in patterns):
            return kind
    if ref_hint:
        return ref_hint
    # 0402/0603/0805/1206 alone are usually passives.  The value prefix or
    # refdes decides which side when available, otherwise capacitor is the
    # safer visual approximation for a two-terminal ceramic part.
    if re.search(r"(?:^|[_ -])(?:0402|0603|0805|1206)(?:$|[_ -])", fp):
        return "capacitor" if re.search(r"[unp]f|nF|uf|μf|pf", value or "", re.I) else "resistor"
    return "generic"


def parse_body_size(footprint: str = "") -> tuple[float, float] | None:
    """Return a nominal body size in mm when a package encodes one.

    This is intentionally approximate and is used for report metadata and
    future renderers.  ``None`` means the caller should use a visual default.
    """
    fp = _norm(footprint).replace("×", "x")

    # A handful of larger packages occur in BOMs without an explicit body
    # dimension.  Keep these defaults close to the package vocabulary so the
    # placement metadata remains physically plausible.  The
    # values describe the moulded or metal body, rather than the full land
    # pattern or courtyard.
    if re.search(r"(?:usb[-_ ]?c|type[-_ ]?c|usb_c|usb2?[-_ ]?type)", fp):
        return (9.0, 7.5)
    if re.search(r"\bqfn[-_ ]?48\b", fp):
        return (7.0, 7.0)
    if re.search(r"\bqfn[-_ ]?32\b", fp) and not re.search(r"\d+x\d+", fp):
        return (5.0, 5.0)
    if re.search(r"sot[-_ ]?223", fp):
        return (6.5, 3.5)
    if re.search(r"(?:tact|button|sw(?:itch)?).*?(?:6x6|6[_-]6)", fp):
        return (6.0, 6.0)
    if re.search(r"(?:tact|button|sw(?:itch)?).*?(?:4\.5x4\.5|4[._-]5[_x-]4[._-]5)", fp):
        return (4.5, 4.5)
    if re.search(r"(?:crystal|xtal|oscillator)", fp):
        # 5032 is the common 5.0 x 3.2 mm can.  3225 is 3.2 x 2.5 mm.
        if re.search(r"(?:5032|5(?:\.0)?x3(?:\.2)?)", fp):
            return (5.0, 3.2)
        if re.search(r"(?:3225|3(?:\.2)?x2(?:\.5)?)", fp):
            return (3.2, 2.5)
        return (3.2, 2.5)
    if re.search(r"(?:inductor|power.?ind|coil|\bind[_-]?)", fp):
        m = re.search(r"(?<!\d)([45](?:\.\d+)?)x\1(?!\d)", fp)
        return (float(m.group(1)), float(m.group(1))) if m else (5.0, 5.0)
    if re.search(r"(?:pin[-_ ]?header|pinheader|header|hdr)", fp):
        # A through-hole header's plastic base is about 2.5 mm wide.  Infer
        # the strip length from the pin count where the footprint provides it.
        count = re.search(r"(?:1x|x|[-_ ])(\d{1,3})(?:p|pin)?(?:[_-]|$)", fp)
        # Most terse header footprints omit the pin count and encode only the
        # pitch.  Use an 8-pin strip as the visual fallback, matching the
        # built-in sample and the browser renderer's conservative default.
        n = int(count.group(1)) if count else 8
        pitch = re.search(r"(?:p|pitch)[-_ ]?(2[._]?54|1[._]?27)", fp)
        p = float(pitch.group(1).replace("_", ".")) if pitch else 2.54
        return (round(max(1, n) * p, 3), 2.5)
    # 0603 means 1.6 x 0.8 mm in metric notation.  Imperial suffixes such as
    # 0603 are common in Chinese BOMs, therefore use metric values here.
    metric = {"0402": (1.0, 0.5), "0603": (1.6, 0.8),
              "0805": (2.0, 1.25), "1206": (3.2, 1.6)}
    for code, size in metric.items():
        if re.search(rf"(?<!\d){code}(?!\d)", fp):
            return size
    m = re.search(r"(?:qfn|qfp|lqfp|dfn|lga)[-_ ]?\d+[-_ ]?(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)", fp)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r"sot[-_ ]?(23|223|323|89)", fp)
    if m:
        return {"23": (3.0, 1.75), "223": (6.5, 3.5), "323": (2.5, 2.0), "89": (4.5, 2.5)}.get(m.group(1), (4.0, 3.0))
    return None


def _rows_from_bom(bom: Any) -> dict[str, dict[str, str]]:
    if isinstance(bom, dict):
        rows = bom.get("components", []) or bom.get("rows", [])
    else:
        rows = getattr(bom, "components", None) or []
    return {str(r.get("designator", "")).strip(): r for r in rows if r.get("designator")}


def _rows_from_cpl(cpl: Any) -> list[dict[str, str]]:
    if isinstance(cpl, dict):
        return list(cpl.get("placements", []) or cpl.get("rows", []) or [])
    return list(getattr(cpl, "placements", None) or [])


def _number(value: Any) -> float | None:
    """Best-effort number conversion used by the advisory DFA checks."""
    if value is None:
        return None
    try:
        text = str(value).strip().replace("mm", "").replace(",", "")
        return float(text) if text else None
    except (TypeError, ValueError):
        return None


def _field(row: dict[str, Any], *names: str) -> Any:
    """Read a row field while accepting common CPL/BOM spellings."""
    lowered = {str(k).strip().lower().replace(" ", "_"): v for k, v in row.items()}
    for name in names:
        key = name.lower().replace(" ", "_")
        if key in lowered:
            return lowered[key]
    return None


def _pad_areas(row: dict[str, Any], kind: str = "pad") -> list[float]:
    """Extract pad/paste areas from optional enriched BOM rows.

    Gerber and ordinary BOM exports do not carry pad geometry.  Integrations
    that do provide it may use a list, a comma-separated string, or one of the
    common singular area fields.  Missing geometry simply yields an empty
    list, keeping this report advisory.
    """
    names = (f"{kind}_areas", f"{kind}_area", f"{kind}area",
             f"{kind}_opening_area" if kind == "paste" else "")
    value = _field(row, *[n for n in names if n])
    if value is None and isinstance(row.get("pads"), (list, tuple)):
        vals = []
        for pad in row["pads"]:
            if isinstance(pad, dict):
                v = _field(pad, f"{kind}_area", f"{kind}area", "area")
                n = _number(v)
                if n is not None:
                    vals.append(n)
        return vals
    if isinstance(value, (list, tuple)):
        return [n for x in value if (n := _number(x)) is not None]
    if isinstance(value, str) and any(sep in value for sep in (",", ";", " ")):
        return [n for x in re.split(r"[,;\s]+", value) if (n := _number(x)) is not None]
    n = _number(value)
    return [n] if n is not None else []


def _layer_key(value: Any) -> str:
    text = str(value or "").strip().lower()
    return "bottom" if text in {"b", "bot", "bottom", "bottomlayer", "底层", "反面"} or "bottom" in text else "top"


def _placement_xy(row: dict[str, Any]) -> tuple[float, float] | None:
    x = _number(_field(row, "x", "mid_x", "posx", "center_x", "ref_x"))
    y = _number(_field(row, "y", "mid_y", "posy", "center_y", "ref_y"))
    return (x, y) if x is not None and y is not None else None


def dfa_checks(records: list[dict[str, Any]], *, smt_parts: int | None = None) -> dict[str, Any]:
    """Run conservative, advisory DFA checks on BOM/CPL records.

    Most standard CPL files contain only coordinates and a package name.  The
    checks therefore use nominal package dimensions and optional enriched
    fields (``pad_areas``, ``paste_areas``, ``silkscreen`` and ``fiducial``).
    They report likely review items and never turn a file into a hard failure.
    """
    rows = list(records or [])
    collisions: list[dict[str, Any]] = []
    cpl_overlaps: list[dict[str, Any]] = []
    paste_ratio: list[dict[str, Any]] = []
    tombstones: list[dict[str, Any]] = []
    polarity: list[dict[str, Any]] = []
    fiducials: list[dict[str, Any]] = []
    placed: list[tuple[dict[str, Any], float, float, float, float, str]] = []

    for row in rows:
        xy = _placement_xy(row)
        if xy:
            fp = str(row.get("footprint", ""))
            size = parse_body_size(fp) or (1.0, 1.0)
            w = _number(_field(row, "body_width", "width", "size_x", "length")) or size[0]
            h = _number(_field(row, "body_height", "height", "size_y", "width")) or size[1]
            # Rotation is used to obtain the axis-aligned bounding box of the
            # nominal body rectangle.  This keeps near/collision checks
            # conservative while still handling diagonal placements instead
            # of treating every angle as a 90-degree swap.
            rot = _number(_field(row, "rotation", "rot", "angle")) or 0.0
            theta = math.radians(rot % 180.0)
            c, s = abs(math.cos(theta)), abs(math.sin(theta))
            w, h = w * c + h * s, w * s + h * c
            placed.append((row, xy[0], xy[1], max(0.01, w), max(0.01, h), _layer_key(_field(row, "layer", "side"))))
        pad = _pad_areas(row, "pad")
        paste = _pad_areas(row, "paste")
        if not paste:
            paste = _pad_areas(row, "paste_opening")
        if pad and paste:
            pa, ps = sum(pad), sum(paste)
            ratio = ps / pa if pa > 0 else None
            if ratio is not None and (ratio < 0.5 or ratio > 1.3):
                paste_ratio.append({"designator": str(row.get("designator", "")),
                                    "ratio": round(ratio, 3), "pad_area": round(pa, 4),
                                    "paste_area": round(ps, 4), "severity": "warning"})
        kind = classify_footprint(str(row.get("footprint", "")), str(row.get("value", "")), str(row.get("designator", "")))
        if kind in {"resistor", "capacitor", "inductor"}:
            if len(pad) == 2:
                lo, hi = min(pad), max(pad)
                if hi > 0 and (hi - lo) / hi > 0.30:
                    tombstones.append({"designator": str(row.get("designator", "")), "pad_areas": pad,
                                       "reason": "两焊盘面积差超过30%，存在立碑风险", "severity": "warning"})
            if len(paste) == 2:
                lo, hi = min(paste), max(paste)
                if hi > 0 and (hi - lo) / hi > 0.30:
                    tombstones.append({"designator": str(row.get("designator", "")), "paste_areas": paste,
                                       "reason": "两侧锡膏面积不对称，存在立碑风险", "severity": "warning"})
        des = str(row.get("designator", ""))
        blob = " ".join(str(row.get(k, "")) for k in ("footprint", "value", "designator", "package"))
        is_fid = bool(re.search(r"fiducial|fid|光学定位", blob, re.I)) or bool(re.match(r"^fid", des, re.I)) or bool(_field(row, "fiducial", "fiducial_like", "optical_mark"))
        if is_fid:
            fiducials.append({"designator": des, "x": _placement_xy(row)[0] if _placement_xy(row) else None,
                              "y": _placement_xy(row)[1] if _placement_xy(row) else None})
        polarized = (kind in {"led", "electrolytic", "qfn", "qfp", "soic", "sot", "sensor", "usb"} or
                     re.match(r"^[dD]\d", des) is not None or re.match(r"^[uU]\d", des) is not None or
                     bool(re.search(r"(?:diode|zener|tvs|electrolytic|tantalum|polar|发光|二极管|电解|钽)", blob, re.I)))
        if polarized:
            marker = _field(row, "silkscreen", "silk", "polarity_mark", "polarity", "marker", "mark")
            if not (marker is True or marker == 1) and (
                    not marker or not re.search(
                        r"[+·•.1]|dot|plus|mark|阴极|正|负", str(marker), re.I)):
                polarity.append({"designator": des, "reason": "未从输入中找到附近极性/1脚丝印标记（近似）", "severity": "warning"})

    # Nominal body rectangles on each side.  A near pair is retained even if
    # dimensions are unknown, while actual rectangle overlap is reported as a
    # stronger collision warning.
    placement_buckets: dict[tuple[int, int], list[int]] = {}
    broad: list[int] = []
    for i, (_row, x, y, w, h, _layer) in enumerate(placed):
        r = max(w, h) / 2 + 0.3
        ix0, iy0 = math.floor((x - r) / _DFA_GRID_CELL), math.floor((y - r) / _DFA_GRID_CELL)
        ix1, iy1 = math.floor((x + r) / _DFA_GRID_CELL), math.floor((y + r) / _DFA_GRID_CELL)
        span = (ix1 - ix0 + 1) * (iy1 - iy0 + 1)
        if span > 10_000:
            broad.append(i)
            continue
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                placement_buckets.setdefault((ix, iy), []).append(i)
    candidate_pairs: list[tuple[int, int]] = []
    seen_pairs: set[tuple[int, int]] = set()
    sampled = False
    for values in placement_buckets.values():
        for ai, i in enumerate(values):
            for j in values[ai + 1:]:
                pair = (i, j) if i < j else (j, i)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                candidate_pairs.append(pair)
                if len(candidate_pairs) >= _DFA_MAX_CANDIDATE_PAIRS:
                    sampled = True
                    break
            if sampled:
                break
        if sampled:
            break
    if not sampled:
        for i in broad:
            for j in range(len(placed)):
                if i == j:
                    continue
                pair = (i, j) if i < j else (j, i)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                candidate_pairs.append(pair)
                if len(candidate_pairs) >= _DFA_MAX_CANDIDATE_PAIRS:
                    sampled = True
                    break
            if sampled:
                break
    for i, j in candidate_pairs:
        a, ax, ay, aw, ah, al = placed[i]
        b, bx, by, bw, bh, bl = placed[j]
        if al != bl:
            continue
        dx, dy = abs(ax - bx), abs(ay - by)
        gapx, gapy = dx - (aw + bw) / 2, dy - (ah + bh) / 2
        if gapx < 0 and gapy < 0 or 0 <= max(gapx, gapy) < 0.3:
            collisions.append({"a": str(a.get("designator", "")), "b": str(b.get("designator", "")),
                               "layer": al, "gap_mm": round(max(gapx, gapy), 3),
                               "overlap": bool(gapx < 0 and gapy < 0), "severity": "warning"})
        if dx < 0.1 and dy < 0.1:
            cpl_overlaps.append({"a": str(a.get("designator", "")), "b": str(b.get("designator", "")),
                                 "layer": al, "distance_mm": round((dx * dx + dy * dy) ** 0.5, 4),
                                 "severity": "warning"})
    # SMT placement count excludes obvious through-hole headers and fixtures.
    if smt_parts is None:
        smt_parts = sum(1 for r in rows if classify_footprint(
            str(r.get("footprint", "")), str(r.get("value", "")),
            str(r.get("designator", ""))) not in {"header"})
    fiducial_warning = bool(smt_parts and len(fiducials) < 2)
    return {"collisions": collisions, "component_collisions": collisions,
            "cpl_overlaps": cpl_overlaps, "paste_aperture": paste_ratio,
            "paste_ratio": paste_ratio, "tombstone": tombstones,
            "tombstone_risk": tombstones, "fiducials": fiducials,
            "fiducial_warning": fiducial_warning, "polarity": polarity,
            "warnings": len(collisions) + len(cpl_overlaps) + len(paste_ratio) + len(tombstones) + len(polarity) + int(fiducial_warning),
            "sampled": sampled,
            "candidate_pair_cap": _DFA_MAX_CANDIDATE_PAIRS,
            "sampling_disclosure": (f"DFA 几何采样上限 {_DFA_MAX_CANDIDATE_PAIRS} 对，已抽样。"
                                    if sampled else "采用空间网格筛选 DFA 候选对。"),
            "disclaimer": "DFA 结果为基于CPL/BOM和标称封装尺寸的近似预警，需在贴片预览与设计工具中复核"}


# Naming aliases used by integrations and the CLI's terminology.
analyze_dfa = dfa_checks
run_dfa_checks = dfa_checks


def component_statistics(bom: Any = None, cpl: Any = None) -> dict[str, Any]:
    """Join BOM metadata to placements and return counts for a CLI report."""
    bmap = _rows_from_bom(bom)
    placements = _rows_from_cpl(cpl)
    records: list[dict[str, Any]] = []
    if placements:
        for p in placements:
            des = str(p.get("designator", "")).strip()
            b = bmap.get(des, {})
            fp = b.get("footprint", "") or p.get("footprint", "")
            value = b.get("value", "") or p.get("value", "")
            merged = dict(b)
            merged.update(p)
            records.append({**merged, "designator": des,
                            "type": classify_footprint(fp, value, des),
                            "footprint": fp, "value": value,
                            "layer": p.get("layer", ""), "rotation": p.get("rotation", p.get("rot", ""))})
    else:
        for des, b in bmap.items():
            records.append({"designator": des, "type": classify_footprint(
                b.get("footprint", ""), b.get("value", ""), des),
                "footprint": b.get("footprint", ""), "value": b.get("value", ""),
                "layer": "", "rotation": ""})
    # Orientation is deliberately a review list. A Gerber/CPL export does
    # not contain enough information to rotate a part safely, so only flag
    # references that should be checked in the SMT preview.
    orientation_risks: list[dict[str, str]] = []
    for r in records:
        des = str(r.get("designator", ""))
        blob = " ".join(str(r.get(k, "")) for k in ("type", "value", "footprint", "designator"))
        kind = str(r.get("type", ""))
        reason = ""
        if re.match(r"^[dD]\d", des) or kind == "led" or re.search(
                r"(?:diode|二极管|稳压|zener|led|发光|指示|tvs|esd)", blob, re.I):
            reason = "二极管/LED 极性方向（阴极/阳极）需核对"
        elif kind == "electrolytic" or re.search(
                r"(?:electrolytic|电解|钽|tantalum|polar)", blob, re.I):
            reason = "电解/钽电容有极性，正负方向需核对"
        elif re.match(r"^[uU]\d", des) or kind in ("qfn", "qfp", "soic", "sot", "usb", "sensor"):
            reason = "IC/模块 1 脚方向需核对"
        if reason:
            orientation_risks.append({"designator": des, "reason": reason,
                                      "value": str(r.get("value", "")),
                                      "footprint": str(r.get("footprint", "")),
                                      "layer": str(r.get("layer", ""))})
            r["orientation_risk"] = True
            r["orientation_reason"] = reason
        else:
            r["orientation_risk"] = False
    counts = Counter(r["type"] for r in records)
    recommendations = orientation_recommendations(records)
    bottom = sum(1 for r in records if str(r.get("layer", "")).lower() in
                 ("b", "bot", "bottom", "底层", "反面") or "bottom" in str(r.get("layer", "")).lower())
    dfa = dfa_checks(records, smt_parts=sum(1 for r in records
                                            if r.get("type") not in {"header"}))
    return {"total": len(records), "placed": len(placements), "bottom": bottom,
            "counts": {k: counts.get(k, 0) for k in COMPONENT_TYPES if counts.get(k, 0)},
            "records": records, "orientation_risks": orientation_risks,
            "orientation_recommendations": recommendations,
            "polarized": orientation_risks, "dfa": dfa,
            # Flat aliases keep lightweight JSON consumers from having to
            # know the nested report shape introduced in v1.4.
            "collisions": dfa["collisions"], "cpl_overlaps": dfa["cpl_overlaps"],
            "paste_ratio": dfa["paste_ratio"], "tombstone": dfa["tombstone"],
            "fiducials": dfa["fiducials"], "fiducial_warning": dfa["fiducial_warning"],
            "polarity_warnings": dfa["polarity"]}


def estimate_price(board_size_mm: tuple[float, float] | list[float] | None,
                   layer_count: int | None,
                   free_prototype: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return deliberately rough PCB price ranges for 5 and 10 pieces.

    The result never pretends to be a quotation.  SMT setup and point fees are
    intentionally left as a text note because they depend on the selected
    parts and current order page.
    """
    disclaimer = "估算，以嘉立创下单页实时报价为准"
    fp = free_prototype or {}
    if board_size_mm is None:
        return {"status": "unknown", "board_size_mm": None,
                "layer_count": layer_count, "free_prototype_eligible": fp.get("eligible"),
                "scenarios": {}, "disclaimer": disclaimer,
                "smt_note": "SMT 另有工程、开机和点数费用，需以下单页报价为准。"}
    try:
        width, height = float(board_size_mm[0]), float(board_size_mm[1])
    except (TypeError, ValueError, IndexError):
        return {"status": "unknown", "board_size_mm": None,
                "layer_count": layer_count, "free_prototype_eligible": fp.get("eligible"),
                "scenarios": {}, "disclaimer": disclaimer,
                "smt_note": "SMT 另有工程、开机和点数费用，需以下单页报价为准。"}
    if width <= 0 or height <= 0:
        return {"status": "unknown", "board_size_mm": [width, height],
                "layer_count": layer_count, "free_prototype_eligible": fp.get("eligible"),
                "scenarios": {}, "disclaimer": disclaimer,
                "smt_note": "SMT 另有工程、开机和点数费用，需以下单页报价为准。"}
    try:
        layers = max(1, int(layer_count)) if layer_count is not None else None
    except (TypeError, ValueError):
        layers = None
    layer_factor = 1.0 + max(0, (layers or 2) - 2) * 0.12
    area_m2 = width * height / 1_000_000.0
    # A missing layer count must stay unknown.  Treating it as a two-layer
    # board would make the coupon hint look more certain than the input is.
    coupon_size = (max(width, height) <= 100 and layers is not None
                   and 1 <= layers <= 6)
    scenarios: dict[str, dict[str, Any]] = {}
    for qty in (5, 10):
        if coupon_size:
            # Rough special-price anchor for orders outside free coupons.
            lo, hi = ((20, 35) if qty == 5 else (25, 45))
        else:
            lo = max(20.0, area_m2 * 330.0 + 20.0) * layer_factor
            hi = max(25.0, area_m2 * 350.0 + 22.0) * layer_factor
            if qty == 10:
                lo *= 1.18
                hi *= 1.25
            lo, hi = round(lo), round(hi)
        scenarios[f"{qty}片"] = {"pcb_range_yuan": [int(lo), int(hi)],
                                  "quantity": qty,
                                  "note": "5片/10片 PCB 粗略区间，不含 SMT 与特殊工艺"}
    tips = ["缩小到 ≤10×10cm 争取免费券范围", "留意每月优惠券，拼板可能影响免费券资格",
            "OSP 通常更省，沉金适合细间距焊盘但费用可能更高"]
    return {"status": "rough", "board_size_mm": [round(width, 2), round(height, 2)],
            "layer_count": layers, "area_m2": round(area_m2, 6),
            "free_prototype_eligible": fp.get("eligible"),
            "coupon_size_range": coupon_size, "scenarios": scenarios,
            "disclaimer": disclaimer,
            "smt_note": "SMT 另有工程、开机和点数费用，无法仅凭 Gerber 准确估算，以报价为准。",
            "tips": tips}


def quote_facts(board_size_mm=None, layer_count=None, drill=None,
                assembly=None, surface_finish="OSP", thickness_mm=1.6):
    """Return copyable, arithmetic-only quote facts.

    Values describe the parsed design and selected options. They are not a
    supplier quotation. ``area_cm2`` is computed from mm coordinates and
    placement counts classify obvious headers as THT while keeping other CPL
    parts in the SMT bucket.
    """
    size = None
    area = None
    try:
        if board_size_mm is not None and len(board_size_mm) >= 2:
            w, h = float(board_size_mm[0]), float(board_size_mm[1])
            if w > 0 and h > 0:
                size = [round(w, 2), round(h, 2)]
                area = round(w * h / 100.0, 4)
    except (TypeError, ValueError, IndexError):
        pass
    holes = 0
    min_hole = None
    if drill is not None:
        if isinstance(drill, dict):
            holes = int(drill.get("holes", drill.get("hole_count", 0)) or 0)
            min_hole = drill.get("min_mm", drill.get(
                "min_hole_mm", drill.get("min_hole", drill.get("min_diameter"))))
        else:
            holes = int(getattr(drill, "hole_count", 0) or 0)
            min_hole = getattr(drill, "min_diameter", None)
    try:
        min_hole = round(float(min_hole), 4) if min_hole is not None else None
    except (TypeError, ValueError):
        min_hole = None
    records = []
    if isinstance(assembly, dict):
        records = list(assembly.get("records", []) or assembly.get("placements", []) or [])
    smd = 0
    tht = 0
    for row in records:
        kind = str(row.get("type", "")).lower()
        if kind in {"header", "connector", "socket", "testpoint", "mounting",
                    "tht", "through_hole"} or \
                any(token in str(row.get("footprint", "")).lower()
                    for token in ("through", "thru", "mounting")):
            tht += 1
        else:
            smd += 1
    try:
        layers = int(layer_count) if layer_count is not None else None
    except (TypeError, ValueError):
        layers = None
    try:
        thickness = float(thickness_mm)
    except (TypeError, ValueError):
        thickness = 1.6
    return {"size_mm": size, "width_mm": size[0] if size else None,
            "height_mm": size[1] if size else None, "area_cm2": area,
            "layers": layers, "layer_count": layers, "holes": holes, "hole_count": holes,
            "min_hole_mm": min_hole, "min_hole": min_hole,
            "smd": smd, "smd_count": smd, "tht": tht, "tht_count": tht,
            "surface_finish": str(surface_finish or "OSP"),
            "thickness_mm": thickness,
            "disclaimer": "仅为解析事实与本地选项，不是厂商实时报价，以当前下单页为准。"}


quote_facts_summary = quote_facts


# Friendly aliases for callers that use the terminology from the UI.
classify_component = classify_footprint
estimate_price_range = estimate_price

