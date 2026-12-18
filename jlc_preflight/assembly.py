"""Small, local-only helpers for placement reports.

The web preview has its own canvas renderer, while this module contains the
shared footprint vocabulary used by the CLI.  Classification is deliberately
conservative.  An unknown package is reported as ``generic`` and never causes
an input file to fail validation.
"""
from __future__ import annotations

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
            records.append({"designator": des, "type": classify_footprint(fp, value, des),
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
    return {"total": len(records), "placed": len(placements), "bottom": bottom,
            "counts": {k: counts.get(k, 0) for k in COMPONENT_TYPES if counts.get(k, 0)},
            "records": records, "orientation_risks": orientation_risks,
            "orientation_recommendations": recommendations,
            "polarized": orientation_risks}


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


# Friendly aliases for callers that use the terminology from the UI.
classify_component = classify_footprint
estimate_price_range = estimate_price

