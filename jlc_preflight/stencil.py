"""Stencil planning helpers for the local order-pack summary.

The values are intentionally approximate. Gerber paste geometry often omits
aperture metadata, so counts are reported as a planning aid and should be
confirmed in the manufacturer's stencil preview.
"""
from __future__ import annotations

from typing import Any, Iterable


def _size(value: Any) -> tuple[float, float] | None:
    if value is None:
        return None
    try:
        a, b = value[0], value[1]
        return (abs(float(a)), abs(float(b)))
    except (TypeError, ValueError, IndexError, KeyError):
        return None


def suggested_frame_size(board_size_mm: Any = None, panel_size_mm: Any = None, **kwargs: Any) -> dict[str, Any]:
    """Choose a common JLC steel-stencil frame size from board or panel size."""
    board_size_mm = kwargs.get("board_size", board_size_mm)
    panel_size_mm = kwargs.get("panel_size", panel_size_mm)
    size = _size(panel_size_mm) or _size(board_size_mm)
    if size is None:
        return {"size_mm": [370, 470], "label": "370×470 mm", "basis": "未知尺寸，保守默认"}
    width, height = sorted(size, reverse=True)
    # The labels describe frame outside dimensions. Keep a margin around the
    # board or panel, and avoid claiming a particular JLC option is guaranteed.
    if width <= 300 and height <= 400:
        frame = (370, 470)
    elif width <= 350 and height <= 450:
        frame = (400, 500)
    elif width <= 400 and height <= 500:
        frame = (450, 550)
    else:
        frame = (500, 600)
    return {"size_mm": list(frame), "label": f"{frame[0]}×{frame[1]} mm",
            "basis": f"按 {width:g}×{height:g} mm 板/拼板尺寸估算"}


def stencil_info_card(paste_layers: Iterable[str] = (), aperture_count: int | None = None,
                      board_size_mm: Any = None, panel_size_mm: Any = None,
                      fine_pitch: bool | None = None, min_pitch_mm: float | None = None,
                      **kwargs: Any) -> dict[str, Any]:
    """Return a Chinese stencil information card for reports and order packs."""
    paste_layers = kwargs.get("layers", paste_layers)
    aperture_count = kwargs.get("apertures", aperture_count)
    board_size_mm = kwargs.get("board_size", board_size_mm)
    panel_size_mm = kwargs.get("panel_size", panel_size_mm)
    min_pitch_mm = kwargs.get("pitch_mm", min_pitch_mm)
    layers = {str(x).strip().lower() for x in (paste_layers or ())}
    top = any(x in layers for x in ("top", "f", "front", "顶", "顶层", "top_paste", "顶层钢网")) or any(("paste" in x or "stencil" in x or "钢网" in x) and (x.startswith(("f", "top", "front")) or "顶" in x) for x in layers)
    bottom = any(x in layers for x in ("bottom", "b", "back", "底", "底层", "bottom_paste", "底层钢网")) or any(("paste" in x or "stencil" in x or "钢网" in x) and (x.startswith(("b", "bot", "bottom", "back")) or "底" in x) for x in layers)
    if aperture_count is None:
        aperture_count = 0
    try:
        apertures = max(0, int(aperture_count))
    except (TypeError, ValueError):
        apertures = 0
    if fine_pitch is None:
        fine_pitch = bool(min_pitch_mm is not None and float(min_pitch_mm) < 0.5)
    try:
        pitch = float(min_pitch_mm) if min_pitch_mm is not None else None
    except (TypeError, ValueError):
        pitch = None
    frame = suggested_frame_size(board_size_mm, panel_size_mm)
    return {
        "paste_layers": {"top": top, "bottom": bottom},
        "top_present": top,
        "bottom_present": bottom,
        "aperture_count_approx": apertures,
        "aperture_count": apertures,
        "frame": frame,
        "suggested_frame_size_mm": frame["size_mm"],
        "frame_size_mm": frame["size_mm"],
        "suggested_frame": frame["label"],
        "fine_pitch": bool(fine_pitch),
        "min_pitch_mm": pitch,
        "half_etch_note": "细间距焊盘可考虑半蚀刻/阶梯钢网，开口与厚度需在钢网预览确认。" if fine_pitch else "普通间距可按常规钢网开口，仍以钢网预览为准。",
        "disclaimer": "钢网尺寸、开口数量和半蚀刻建议均为近似值，最终以嘉立创下单页与钢网预览为准。",
    }


def stencil_info_from_report(report: Any) -> dict[str, Any]:
    """Build a card from a checker Report, counting paste flashes approximately."""
    layers = []
    apertures = 0
    min_pitch = None
    for label, key in (("top", "top_paste"), ("bottom", "bottom_paste")):
        if key in getattr(report, "layers", {}):
            layers.append(label)
    # GerberInfo objects are not retained on Report, so callers may provide an
    # aperture count through an optional attribute. Keep this hook explicit.
    for attr in ("stencil_aperture_count", "paste_aperture_count"):
        if hasattr(report, attr):
            try:
                apertures = int(getattr(report, attr))
            except (TypeError, ValueError):
                pass
    return stencil_info_card(paste_layers=layers, aperture_count=apertures,
                             board_size_mm=getattr(report, "board_size_mm", None),
                             panel_size_mm=getattr(report, "panel_size_mm", None),
                             min_pitch_mm=min_pitch)
