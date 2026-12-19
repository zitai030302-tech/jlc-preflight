"""Local Gerber panelization helpers for jlc-preflight v1.4.1.

The panelizer intentionally works on the simplified geometry retained by the
preflight parser.  It is suitable for rectangular student boards and emits a
small, standards-compliant RS-274X/Excellon archive.  Manufacturing approval
still belongs to the board house preview.
"""
from __future__ import annotations

import io
import os
import re
import zipfile
from dataclasses import dataclass
from typing import Iterable

from . import gerber as G
from .drill import DrillInfo, parse_drill


@dataclass
class PanelResult:
    data: bytes
    cols: int
    rows: int
    gap_mm: float
    style: str
    width_mm: float
    height_mm: float
    warnings: list[str]
    drill_holes: int
    layer_files: list[str]
    rails: bool = False
    tool_holes: int = 0
    fiducials: int = 0
    tab_width_mm: float = 0.1

    @property
    def zip_bytes(self) -> bytes:
        """Compatibility alias for callers that expect a named archive field."""
        return self.data

    @property
    def output(self) -> bytes:
        return self.data

    def __bytes__(self) -> bytes:
        return self.data

    def write(self, path: str) -> str:
        with open(path, "wb") as fh:
            fh.write(self.data)
        return path


def _coord(v: float) -> str:
    # 4.6 format, mm.  Keep a fixed six digit fractional part.
    return f"{int(round(v * 1_000_000)):010d}"


def _aperture_key(shape: str, w: float, h: float) -> tuple:
    return (str(shape or "C").upper()[:1], round(float(w), 6), round(float(h), 6))


def _aperture_defs(items: list[tuple]) -> tuple[dict[tuple, int], list[str]]:
    amap: dict[tuple, int] = {}
    defs: list[str] = []
    for item in items:
        key = _aperture_key(*item)
        if key in amap:
            continue
        code = 10 + len(amap)
        amap[key] = code
        shape, w, h = key
        if shape in ("R", "O"):
            param = f"{w:.6f}X{h:.6f}"
            defs.append(f"%ADD{code}{shape},{param}*%")
        elif shape == "P":
            defs.append(f"%ADD{code}P,{w:.6f}*%")
        else:
            defs.append(f"%ADD{code}C,{w:.6f}*%")
    return amap, defs


def _write_layer(name: str, file_function: str,
                 geoms: list[tuple]) -> bytes:
    # Collect the aperture dimensions used by transformed geometry.
    aps: list[tuple] = []
    for g in geoms:
        if g[0] == "seg":
            aps.append(("C", g[5], g[5]))
        elif g[0] == "flash":
            aps.append((g[5], g[3], g[4]))
        elif g[0] == "region":
            aps.append(("C", 0.1, 0.1))
    amap, defs = _aperture_defs(aps)
    out = ["G04 jlc-preflight panel v1.4.1*%",
           "%TF.GenerationSoftware,jlc-preflight*%",
           f"%TF.FileFunction,{file_function}*%",
           "%FSLAX46Y46*%", "%MOMM*%"]
    out.extend(defs)
    cur = None
    for g in geoms:
        typ = g[0]
        if typ == "seg":
            _, x1, y1, x2, y2, width = g
            key = ("C", width, width)
            code = amap[_aperture_key(*key)]
            if cur != code:
                out.append(f"D{code}*")
                cur = code
            out.append(f"X{_coord(x1)}Y{_coord(y1)}D02*")
            out.append(f"X{_coord(x2)}Y{_coord(y2)}D01*")
        elif typ == "flash":
            _, x, y, w, h, shape = g
            key = _aperture_key(shape, w, h)
            code = amap[key]
            if cur != code:
                out.append(f"D{code}*")
                cur = code
            out.append(f"X{_coord(x)}Y{_coord(y)}D03*")
        elif typ == "region":
            pts = list(g[1])
            if len(pts) < 3:
                continue
            # Region uses a zero-width aperture. A standard 0.1 mm circle is
            # selected for parser compatibility; the fill is defined by G36.
            key = ("C", 0.1, 0.1)
            if key not in amap:
                amap[key] = 10 + len(amap)
                out.append(f"%ADD{amap[key]}C,0.100000*%")
            code = amap[key]
            if cur != code:
                out.append(f"D{code}*")
                cur = code
            x0, y0 = pts[0]
            out.extend(["G36*", f"X{_coord(x0)}Y{_coord(y0)}D02*"])
            for x, y in pts[1:]:
                out.append(f"X{_coord(x)}Y{_coord(y)}D01*")
            out.extend([f"X{_coord(x0)}Y{_coord(y0)}D01*", "G37*"])
    out.extend(["M02*"])
    return ("\n".join(out) + "\n").encode("ascii")


def _outline_geoms(width: float, height: float, cols: int, rows: int,
                   board_w: float, board_h: float, gap: float,
                   style: str, tab_width: float = 0.1) -> tuple[list[tuple], list[tuple[float, float, float]]]:
    geoms: list[tuple] = []
    tabs: list[tuple[float, float, float]] = []
    if style == "vcut":
        # V-cut output carries one unambiguous outside rectangle. Internal
        # cut lines are appended below and are kept straight by construction.
        geoms.extend([
            ("seg", 0, 0, width, 0, 0.1),
            ("seg", width, 0, width, height, 0.1),
            ("seg", width, height, 0, height, 0.1),
            ("seg", 0, height, 0, 0, 0.1),
        ])
    else:
        # Keep each board contour and add the outer panel contour. The outer
        # contour is a closed manufacturing boundary, while short bridge
        # segments show where the mouse-bite tabs join adjacent boards.
        geoms.extend([
            ("seg", 0, 0, width, 0, 0.1),
            ("seg", width, 0, width, height, 0.1),
            ("seg", width, height, 0, height, 0.1),
            ("seg", 0, height, 0, 0, 0.1),
        ])
        for r in range(rows):
            for c in range(cols):
                ox, oy = c * (board_w + gap), r * (board_h + gap)
                mx, my = ox + board_w / 2, oy + board_h / 2
                def edge(a, b, split=None):
                    if split is None:
                        geoms.append(("seg", a[0], a[1], b[0], b[1], 0.1))
                    elif a[0] == b[0]:
                        geoms.extend([("seg", a[0], a[1], split[0], split[1], 0.1),
                                      ("seg", split[0], split[1], b[0], b[1], 0.1)])
                    else:
                        geoms.extend([("seg", a[0], a[1], split[0], split[1], 0.1),
                                      ("seg", split[0], split[1], b[0], b[1], 0.1)])
                edge((ox, oy), (ox + board_w, oy), (mx, oy) if r > 0 else None)
                edge((ox + board_w, oy), (ox + board_w, oy + board_h),
                     (ox + board_w, my) if c < cols - 1 else None)
                edge((ox + board_w, oy + board_h), (ox, oy + board_h),
                     (mx, oy + board_h) if r < rows - 1 else None)
                edge((ox, oy + board_h), (ox, oy),
                     (ox, my) if c > 0 else None)
    if style == "mousebite":
        # Three 0.5-mm perforations across a 2-mm default gap. For narrower
        # gaps, fit one or more holes while retaining a 0.25-mm edge margin.
        n = max(1, int(round(max(gap - 0.5, 0.5) / 0.5)))
        for r in range(rows):
            for c in range(cols - 1):
                x = (c + 1) * board_w + c * gap
                y0 = r * (board_h + gap) + board_h / 2
                # A narrow closed bridge contour keeps endpoint parity valid
                # for CAM outline checkers while visually connecting edges.
                half = max(0.05, float(tab_width) / 2)
                ylo, yhi = y0 - half, y0 + half
                geoms.extend([("seg", x, ylo, x + gap, ylo, 0.1),
                              ("seg", x + gap, ylo, x + gap, yhi, 0.1),
                              ("seg", x + gap, yhi, x, yhi, 0.1),
                              ("seg", x, yhi, x, ylo, 0.1)])
                for i in range(n):
                    xx = x + gap * (i + 1) / (n + 1)
                    tabs.append((xx, y0, 0.5))
        for r in range(rows - 1):
            for c in range(cols):
                y = (r + 1) * board_h + r * gap
                x0 = c * (board_w + gap) + board_w / 2
                half = max(0.05, float(tab_width) / 2)
                xlo, xhi = x0 - half, x0 + half
                geoms.extend([("seg", xlo, y, xlo, y + gap, 0.1),
                              ("seg", xlo, y + gap, xhi, y + gap, 0.1),
                              ("seg", xhi, y + gap, xhi, y, 0.1),
                              ("seg", xhi, y, xlo, y, 0.1)])
                for i in range(n):
                    yy = y + gap * (i + 1) / (n + 1)
                    tabs.append((x0, yy, 0.5))
    else:  # vcut: straight cut lines on the mechanical/profile layer
        for c in range(1, cols):
            x = c * board_w + (c - 0.5) * gap
            geoms.append(("seg", x, 0, x, height, 0.1))
        for r in range(1, rows):
            y = r * board_h + (r - 0.5) * gap
            geoms.append(("seg", 0, y, width, y, 0.1))
    return geoms, tabs


def _read_source(source) -> tuple[list[G.GerberInfo], list[DrillInfo]]:
    if isinstance(source, (list, tuple)):
        gs = [x for x in source if isinstance(x, G.GerberInfo)]
        ds = [x for x in source if isinstance(x, DrillInfo)]
        return gs, ds
    path = os.fspath(source)
    entries: list[tuple[str, bytes]] = []
    if os.path.isdir(path):
        for root, _, names in os.walk(path):
            for n in sorted(names):
                p = os.path.join(root, n)
                with open(p, "rb") as fh:
                    entries.append((os.path.relpath(p, path), fh.read()))
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            entries = [(i.filename, zf.read(i)) for i in zf.infolist() if not i.is_dir()]
    else:
        with open(path, "rb") as fh:
            entries = [(os.path.basename(path), fh.read())]
    gs: list[G.GerberInfo] = []
    ds: list[DrillInfo] = []
    for n, b in entries:
        base = os.path.basename(n)
        text = b.decode("latin-1", "ignore")
        if G.looks_like_drill(text[:8000]) or G.identify_layer(base, text[:8000]) == G.DRILL:
            ds.append(parse_drill(base, text))
        elif G.looks_like_gerber(text[:8000]) or os.path.splitext(base.lower())[1] in G.GERBER_EXTS:
            gs.append(G.parse_gerber(base, text))
    return gs, ds


def _panelize_impl(source, cols: int, rows: int, gap_mm: float = 2.0,
                   style: str = "mousebite", rails: bool = False,
                   tool_holes: bool = False, fiducials: bool = False,
                   tab_width_mm: float = 0.1) -> PanelResult:
    """Panelize a Gerber archive/folder or parsed ``GerberInfo`` list.

    Board coordinates are normalized to the outline bounding-box origin. A
    non-rectangular outline is represented by its bounding box and a warning.
    ``style`` is ``mousebite`` or ``vcut``.
    """
    try:
        cols, rows = int(cols), int(rows)
        gap_mm = float(gap_mm)
    except (TypeError, ValueError) as exc:
        raise ValueError("cols/rows/gap must be numeric") from exc
    if cols < 1 or rows < 1:
        raise ValueError("cols and rows must be >= 1")
    if gap_mm < 0:
        raise ValueError("gap must be >= 0 mm")
    style = str(style).lower().replace("-", "")
    if style in ("mousebite", "mousebite", "stamp", "邮票孔"):
        style = "mousebite"
    elif style in ("vcut", "v-cut", "v割"):
        style = "vcut"
    else:
        raise ValueError("style must be mousebite or vcut")
    gerbers, drills = _read_source(source)
    if not gerbers:
        raise ValueError("未找到 Gerber 图层")
    outline = next((g for g in gerbers if g.layer == G.OUTLINE and g.bbox), None)
    ref = outline or next((g for g in gerbers if g.bbox), None)
    if not ref or not ref.bbox:
        raise ValueError("无法从 Gerber 推断板框尺寸")
    xmin, ymin, xmax, ymax = ref.bbox
    board_w, board_h = xmax - xmin, ymax - ymin
    if board_w <= 0 or board_h <= 0:
        raise ValueError("板框尺寸无效")
    core_width = cols * board_w + (cols - 1) * gap_mm
    core_height = rows * board_h + (rows - 1) * gap_mm
    rail = 5.0 if rails else 0.0
    width = core_width + 2 * rail
    height = core_height + 2 * rail
    warnings = ["拼板后免费打样券通常不适用，可能收拼板费，以嘉立创下单页为准。",
                "生成后务必在嘉立创预览确认。"]
    if outline and outline.geometry:
        # More than four unique vertices/segments means we cannot guarantee a
        # rectangular board contour. Still produce a safe bounding-box panel.
        segs = [g for g in outline.geometry if g[0] == "seg"]
        if len(segs) != 4:
            warnings.insert(0, "原板框不是简单矩形，已按包围盒拼板，请在预览中核对。")
    else:
        warnings.insert(0, "未能解析闭合板框，已按包围盒拼板，请在预览中核对。")
    layer_geoms: dict[str, list[tuple]] = {}
    layer_names: dict[str, str] = {}
    for gi, g in enumerate(gerbers):
        if g.layer == G.DRILL:
            continue
        # Preserve unknown layers with a stable suffix. Duplicate same-kind
        # files are merged into one output layer.
        key = g.layer
        layer_geoms.setdefault(key, [])
        layer_names.setdefault(key, g.layer)
        for item in g.geometry:
            typ = item[0]
            for r in range(rows):
                for c in range(cols):
                    ox = rail + c * (board_w + gap_mm) - xmin
                    oy = rail + r * (board_h + gap_mm) - ymin
                    if typ == "seg":
                        _, x1, y1, x2, y2, w = item
                        layer_geoms[key].append(("seg", x1 + ox, y1 + oy,
                                                 x2 + ox, y2 + oy, w))
                    elif typ == "flash":
                        _, x, y, w, h, shape = item
                        layer_geoms[key].append(("flash", x + ox, y + oy, w, h, shape))
                    elif typ == "region":
                        layer_geoms[key].append(("region", tuple((x + ox, y + oy) for x, y in item[1])))
    # Generate the panel profile in board coordinates, translate it onto the
    # rails, then add the true outer rectangle around the complete panel.
    outline_items, tab_holes = _outline_geoms(core_width, core_height, cols, rows,
                                               board_w, board_h, gap_mm, style, tab_width_mm)
    if rail:
        shifted = []
        for g in outline_items:
            if g[0] == "seg":
                shifted.append(("seg", g[1] + rail, g[2] + rail, g[3] + rail, g[4] + rail, g[5]))
            elif g[0] == "flash":
                shifted.append(("flash", g[1] + rail, g[2] + rail, g[3], g[4], g[5]))
            elif g[0] == "region":
                shifted.append(("region", tuple((x + rail, y + rail) for x, y in g[1])))
            else:
                shifted.append(g)
        outline_items = shifted
        tab_holes = [(x + rail, y + rail, d) for x, y, d in tab_holes]
    # Always carry the outside manufacturing boundary.  For no rails this is
    # already present in _outline_geoms, while rails need the larger contour.
    if rail:
        outline_items[:0] = [("seg", 0, 0, width, 0, 0.1),
                             ("seg", width, 0, width, height, 0.1),
                             ("seg", width, height, 0, height, 0.1),
                             ("seg", 0, height, 0, 0, 0.1)]
    layer_geoms[G.OUTLINE] = outline_items
    layer_names[G.OUTLINE] = "outline"
    if rail:
        # Put a visible rail boundary on the top legend layer as well as the
        # mechanical profile.  This makes the 5 mm processing edge apparent
        # in a CAM preview and keeps the panel archive self-describing.
        silk = layer_geoms.setdefault(G.TOP_SILK, [])
        inset = 1.0
        silk.extend([
            ("seg", inset, inset, width - inset, inset, 0.1),
            ("seg", width - inset, inset, width - inset, height - inset, 0.1),
            ("seg", width - inset, height - inset, inset, height - inset, 0.1),
            ("seg", inset, height - inset, inset, inset, 0.1),
        ])
    # Merge and transform drill holes, preserving distinct diameters.
    all_holes: list[tuple[float, float, float]] = []
    for d in drills:
        for x, y, dia in d.holes:
            for r in range(rows):
                for c in range(cols):
                    ox = rail + c * (board_w + gap_mm) - xmin
                    oy = rail + r * (board_h + gap_mm) - ymin
                    all_holes.append((x + ox, y + oy, dia or 0.3))
    all_holes.extend(tab_holes)
    tool_count = 0
    if tool_holes:
        # Four 3.2 mm NPTH tools, 2.5 mm in from each rail corner.
        inset = 2.5
        all_holes.extend([(inset, inset, 3.2), (width - inset, inset, 3.2),
                          (width - inset, height - inset, 3.2),
                          (inset, height - inset, 3.2)])
        tool_count = 4
    fid_count = 0
    if fiducials:
        # Fiducials are placed on the rail area, one per corner when rails are
        # enabled.  Copper pad is 1 mm, soldermask opening is 2 mm.
        pts = [(rail / 2, rail / 2), (width - rail / 2, rail / 2),
               (rail / 2, height - rail / 2), (width - rail / 2, height - rail / 2)] if rail else [(2.0, 2.0), (width - 2.0, height - 2.0)]
        for x, y in pts:
            layer_geoms.setdefault(G.TOP_CU, []).append(("flash", x, y, 1.0, 1.0, "C"))
            layer_geoms.setdefault(G.TOP_MASK, []).append(("flash", x, y, 2.0, 2.0, "C"))
            layer_geoms.setdefault(G.TOP_SILK, []).extend([
                ("seg", x - 1.2, y - 1.2, x + 1.2, y - 1.2, 0.1),
                ("seg", x + 1.2, y - 1.2, x + 1.2, y + 1.2, 0.1),
                ("seg", x + 1.2, y + 1.2, x - 1.2, y + 1.2, 0.1),
                ("seg", x - 1.2, y + 1.2, x - 1.2, y - 1.2, 0.1)])
            fid_count += 1
    # Emit zip members with descriptive names and one canonical layer per kind.
    output = io.BytesIO()
    layer_files: list[str] = []
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        for kind in sorted(layer_geoms):
            ext = {G.TOP_CU: "gtl", G.BOT_CU: "gbl", G.TOP_MASK: "gts",
                   G.BOT_MASK: "gbs", G.TOP_SILK: "gto", G.BOT_SILK: "gbo",
                   G.TOP_PASTE: "gtp", G.BOT_PASTE: "gbp", G.OUTLINE: "gko"}.get(kind, "gbr")
            if kind == G.OUTLINE and style == "vcut":
                name = f"panel_{cols}x{rows}_vcut.gko"
            else:
                name = f"panel_{cols}x{rows}_{ext}.{ext}"
            ff = {G.TOP_CU: "Copper,L1,Top", G.BOT_CU: "Copper,L2,Bot",
                  G.TOP_MASK: "Soldermask,Top", G.BOT_MASK: "Soldermask,Bot",
                  G.TOP_SILK: "Legend,Top", G.BOT_SILK: "Legend,Bot",
                  G.TOP_PASTE: "Paste,Top", G.BOT_PASTE: "Paste,Bot",
                  G.OUTLINE: "Profile"}.get(kind, "Other")
            zf.writestr(name, _write_layer(name, ff, layer_geoms[kind]))
            layer_files.append(name)
        if all_holes:
            tool_by_dia: dict[float, int] = {}
            for _, _, dia in all_holes:
                key = round(dia, 6)
                if key not in tool_by_dia:
                    tool_by_dia[key] = len(tool_by_dia) + 1
            lines = ["M48", ";FILE_FORMAT=4:3", "; Generated by jlc-preflight v1.4.1", "; NPTH tool holes are included; verify drill type in JLC preview", "METRIC,TZ"]
            for dia, t in tool_by_dia.items():
                lines.append(f"T{t:02d}C{dia:.3f}")
            lines.append("%")
            for x, y, dia in all_holes:
                lines.append(f"T{tool_by_dia[round(dia, 6)]:02d}")
                lines.append(f"X{x:.3f}Y{y:.3f}")
            lines.append("M30")
            dname = f"panel_{cols}x{rows}_PTH.drl"
            zf.writestr(dname, ("\n".join(lines) + "\n").encode("ascii"))
            layer_files.append(dname)
        zf.writestr("README_拼板说明.txt", ("\n".join([
            "jlc-preflight v1.4.1 自动拼板结果", f"阵列 {cols}×{rows}，间隙 {gap_mm:g} mm，方式 {style}",
            f"工艺边：{'上下左右各 5 mm' if rails else '未启用'}；工具孔：{tool_count}；光学点：{fid_count}；桥宽：{tab_width_mm:g} mm",
            *warnings, "V-cut 需要直线贯穿切割，具体规则以嘉立创下单页为准。",
        ]) + "\n").encode("utf-8"))
    return PanelResult(output.getvalue(), cols, rows, gap_mm, style,
                       width, height, warnings, len(all_holes), layer_files,
                       bool(rails), tool_count, fid_count, float(tab_width_mm))



def panelize(source, *args, cols=None, rows=None, gap_mm=2.0, style="mousebite", drills=None, gap=None, panel_gap=None,
             rails=False, tool_holes=False, fiducials=False, tab_width_mm=0.1,
             panel_rails=None, panel_tool_holes=None, panel_fiducials=None, breakaway_tab_width=None) -> PanelResult:
    """Panelize a path or analyzed objects.

    Accepted forms include ``panelize(path, 2, 2)``,
    ``panelize(path, cols=2, rows=2)``, and
    ``panelize(gerbers, drills, cols=2, rows=2)`` for callers that already
    parsed the source with :mod:`jlc_preflight.gerber` and :mod:`drill`.
    """
    if gap is not None:
        gap_mm = gap
    if panel_gap is not None:
        gap_mm = panel_gap
    if panel_rails is not None:
        rails = panel_rails
    if panel_tool_holes is not None:
        tool_holes = panel_tool_holes
    if panel_fiducials is not None:
        fiducials = panel_fiducials
    if breakaway_tab_width is not None:
        tab_width_mm = breakaway_tab_width
    # Preserve concise positional APIs used by the CLI and library callers.
    if args:
        if isinstance(args[0], (list, tuple)):
            if drills is None:
                drills = args[0]
            if len(args) > 1 and cols is None:
                cols = args[1]
            if len(args) > 2 and rows is None:
                rows = args[2]
            if len(args) > 3:
                gap_mm = args[3]
            if len(args) > 4:
                style = args[4]
        else:
            if cols is None:
                cols = args[0]
            if len(args) > 1 and rows is None:
                rows = args[1]
            if len(args) > 2:
                gap_mm = args[2]
            if len(args) > 3:
                style = args[3]
    if isinstance(source, tuple) and len(source) == 2 and isinstance(source[0], (list, tuple)):
        source, embedded_drills = source
        if drills is None:
            drills = embedded_drills
    if cols is None or rows is None:
        raise ValueError("cols and rows are required")
    if drills is not None:
        source = list(source) + list(drills)
    return _panelize_impl(source, int(cols), int(rows), float(gap_mm), style,
                          bool(rails), bool(tool_holes), bool(fiducials), float(tab_width_mm))

def panelize_zip(source: str, output: str, cols: int, rows: int,
                 gap_mm: float = 2.0, style: str = "mousebite", **options) -> PanelResult:
    """Convenience API used by the CLI and external scripts."""
    result = panelize(source, cols, rows, gap_mm, style, **options)
    result.write(output)
    return result

# Compatibility aliases for small scripts and notebooks.
generate_panel = panelize_zip
panelize_gerbers = panelize
