"""Preflight orchestration: collect files, run checks, score.

Thresholds follow JLC's published process capabilities
(https://www.jlc.com/portal/vtechnology.html):
- 1-64 layers; min trace/space 1oz: 2-layer 0.10/0.10mm, multilayer 0.09/0.09mm
- drill 0.15-6.3mm (2-layer/multilayer); 0.1mm microvia only 2-12 layer, board <=1mm
- min via 0.15mm ID / 0.25mm OD; min board 3x3mm; max ~560x460 (HDI)
- silkscreen line >=0.15mm, height >=1mm
"""
from __future__ import annotations

import io
import math
import os
import zipfile
from dataclasses import dataclass, field

from . import gerber as G
from .bomcpl import (BomInfo, CplInfo, decode_bytes, detect_table_kind,
                      parse_bom, parse_cpl)
from .drill import DrillInfo, aggregate_drill_chart, parse_drill
from .assembly import component_statistics, estimate_price, orientation_csv, quote_facts
from .stencil import stencil_info_card
from .drc import findings_for_drc, run_drc
from .profile import load_profile
from .kicad import load_kicad, to_gerber_infos

PASS, WARN, FAIL, INFO = "pass", "warn", "fail", "info"
DEDUCTIONS = {FAIL: 15, WARN: 5, PASS: 0, INFO: 0}

# This is deliberately kept as a range check.  Coupon availability and the
# exact manufacturing options are account/order dependent and can change.
# The official coupon page is included in reports so students can verify the
# current rules before placing an order.
FREE_PROTOTYPE_URL = "https://www.jlc.com/portal/server_guide_65083.html"
FREE_PROTOTYPE_MAX_MM = 100.0
FREE_PROTOTYPE_MAX_LAYERS = 6


def free_prototype_eligibility(
    board_size_mm: tuple[float, float] | None,
    layer_count: int | None,
) -> dict:
    """Return the size/layer part of the free-prototype range check.

    ``eligible`` is ``True`` or ``False`` when both inputs are known and
    ``None`` when the Gerber data cannot establish the range.  This does not
    promise a free order.  FR-4, surface-finish coupon type (OSP/ENIG), coupon account conditions, quantity and
    other options still have to match the current JLC rules.
    """
    size_ok: bool | None
    excess_mm: dict[str, float] = {}
    if board_size_mm is None:
        size_ok = None
    else:
        try:
            width, height = (float(board_size_mm[0]), float(board_size_mm[1]))
        except (TypeError, ValueError, IndexError):
            size_ok = None
            width = height = 0.0
        else:
            size_ok = width <= FREE_PROTOTYPE_MAX_MM and height <= FREE_PROTOTYPE_MAX_MM
            if width > FREE_PROTOTYPE_MAX_MM:
                excess_mm["length"] = round(width - FREE_PROTOTYPE_MAX_MM, 2)
            if height > FREE_PROTOTYPE_MAX_MM:
                excess_mm["width"] = round(height - FREE_PROTOTYPE_MAX_MM, 2)

    if layer_count is None:
        layers_ok: bool | None = None
    else:
        try:
            layers_ok = 1 <= int(layer_count) <= FREE_PROTOTYPE_MAX_LAYERS
        except (TypeError, ValueError):
            layers_ok = None

    if size_ok is False or layers_ok is False:
        eligible: bool | None = False
        status = "out_of_range"
        reasons: list[str] = []
        if size_ok is False:
            labels = {"length": "长度", "width": "宽度"}
            bits = [f"{labels.get(k, k)}超出 {v:g}mm" for k, v in excess_mm.items()]
            reasons.append("尺寸" + "、".join(bits))
        if layers_ok is False:
            try:
                n = int(layer_count)  # type: ignore[arg-type]
                reasons.append(f"层数 {n} 超过 6 层" if n > 6 else f"层数 {n} 不在 1–6 层")
            except (TypeError, ValueError):
                reasons.append("层数无法识别")
        hint = "；".join(reasons) + "。缩小到 10cm 内、并使用 1–6 层才属于尺寸/层数范围。"
    elif size_ok is True and layers_ok is True:
        eligible = True
        status = "within_range"
        hint = "尺寸和层数在免费打样范围内，仍需在下单页确认 FR-4、表面处理券种（OSP/沉金）与优惠券条件。"
    else:
        eligible = None
        status = "unknown"
        missing: list[str] = []
        if size_ok is None:
            missing.append("板子尺寸")
        if layers_ok is None:
            missing.append("层数")
        hint = "无法判断" + "、".join(missing) + "。补齐板框/铜箔层后再看，最终以嘉立创官网最新规则为准。"

    return {
        "eligible": eligible,
        "status": status,
        # Keep both names useful to callers that want a short boolean and to
        # callers that need to distinguish an unknown board from an over-limit
        # board.
        "within_range": eligible,
        "size_ok": size_ok,
        "layers_ok": layers_ok,
        "board_size_mm": list(board_size_mm) if board_size_mm is not None else None,
        "layer_count": layer_count,
        "excess_mm": excess_mm,
        "hint": hint,
        "coupon_note": "每月 2 张免费打样券，券有效期 30 天；上月付费 PCB 订单少于 ¥20 时仅限 EDA 专用券，需原生立创EDA设计。"
                       "是否可用以官网最新规则为准。",
        "coupon_count_monthly": 2,
        "coupon_valid_days": 30,
        "material": "FR-4",
        "surface_finish": "OSP",
        "max_size_mm": [FREE_PROTOTYPE_MAX_MM, FREE_PROTOTYPE_MAX_MM],
        "max_layers": FREE_PROTOTYPE_MAX_LAYERS,
        "official_url": FREE_PROTOTYPE_URL,
    }

JUNK_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".pdf", ".doc", ".docx",
             ".ds_store", ".db", ".log", ".bak", ".tmp"}


@dataclass
class Finding:
    level: str
    category: str
    title: str
    detail: str = ""
    fix: str = ""          # one-line 「怎么改」 hint for fail/warn findings

    def to_dict(self) -> dict:
        d = {"level": self.level, "category": self.category,
             "title": self.title, "detail": self.detail}
        if self.fix:
            d["fix"] = self.fix
        return d


@dataclass
class Report:
    source: str
    findings: list[Finding] = field(default_factory=list)
    layers: dict[str, list[str]] = field(default_factory=dict)
    layer_count: int | None = None
    board_size_mm: tuple[float, float] | None = None
    # Absolute Gerber coordinate bounds.  Keeping this separately from the
    # size allows CPL validation to handle boards whose origin is not (0, 0).
    board_bbox_mm: tuple[float, float, float, float] | None = None
    drill: DrillInfo | None = None
    bom: BomInfo | None = None
    cpl: CplInfo | None = None
    file_count: int = 0
    min_trace_mm: float | None = None
    order_checklist: list[dict] = field(default_factory=list)
    free_prototype: dict = field(default_factory=dict)
    assembly: dict = field(default_factory=dict)
    price_estimate: dict = field(default_factory=dict)
    quote_facts: dict = field(default_factory=dict)
    # Conservative geometry check for silkscreen ink crossing copper pads.
    # Kept separately so the web renderer can draw toggleable markers.
    silkscreen_over_pad: dict = field(default_factory=dict)
    # Advisory geometry DRC metrics.  They intentionally do not affect the
    # headline score because Gerber data has no reliable net information.
    drc: dict = field(default_factory=dict)
    orientation_suggestions: list[dict] = field(default_factory=list)
    impedance: dict = field(default_factory=dict)
    # Flattened rows for the offline viewer's drill chart.
    drill_chart: list[dict] = field(default_factory=list)
    # Active board-house capability profile used for advisory thresholds.
    profile: dict = field(default_factory=lambda: load_profile("jlc"))
    # Approximate paste-layer/stencil planning information.
    stencil: dict = field(default_factory=dict)

    def add(self, level: str, category: str, title: str, detail: str = "",
            fix: str = ""):
        self.findings.append(Finding(level, category, title, detail, fix))

    @property
    def score(self) -> int:
        # Silkscreen-over-pad is advisory. The lightweight geometry model
        # cannot reliably distinguish a reference label from every artwork
        # annotation, so it is reported without changing the headline score.
        return max(0, 100 - sum(
            DEDUCTIONS[f.level] for f in self.findings
            if f.category not in ("DFM", "DFA")))

    @property
    def grade(self) -> str:
        s = self.score
        if s >= 90:
            return "优秀，可直接下单"
        if s >= 75:
            return "基本可下单"
        if s >= 60:
            return "建议修改后再下单"
        return "不建议下单，先修问题"

    def summary(self) -> dict[str, list[str]]:
        return {
            "下单前必改": [f.title for f in self.findings if f.level == FAIL],
            "建议改": [f.title for f in self.findings if f.level == WARN],
            "没问题": [f.title for f in self.findings if f.level == PASS],
        }

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "score": self.score,
            "grade": self.grade,
            "layer_count": self.layer_count,
            "board_size_mm": list(self.board_size_mm) if self.board_size_mm else None,
            "board_bbox_mm": list(self.board_bbox_mm) if self.board_bbox_mm else None,
            "layers": self.layers,
            "file_count": self.file_count,
            "drill": None if not self.drill else {
                "holes": self.drill.hole_count,
                "slots": self.drill.slot_count,
                "min_mm": self.drill.min_diameter,
                "max_mm": self.drill.max_diameter,
                "tools": {str(k): v for k, v in sorted(self.drill.tools.items())},
                "chart": self.drill_chart,
            },
            "drill_chart": self.drill_chart,
            "profile": self.profile,
            "min_trace_mm": self.min_trace_mm,
            "stencil": self.stencil,
            "summary": self.summary(),
            "order_checklist": self.order_checklist,
            "free_prototype": self.free_prototype,
            "assembly": self.assembly,
            "orientation_risks": (self.assembly.get("orientation_risks", [])
                                  if self.assembly else []),
            "polarized": (self.assembly.get("polarized", [])
                           if self.assembly else []),
            "silkscreen_over_pad": self.silkscreen_over_pad,
            "drc": self.drc,
            "orientation_suggestions": self.orientation_suggestions,
            "impedance": self.impedance,
            "price_estimate": self.price_estimate,
            "quote_facts": self.quote_facts,
            "bom": None if not self.bom else {
                "filename": self.bom.filename,
                "rows": self.bom.rows,
                "designators": self.bom.designators,
                "missing_lcsc": self.bom.missing_lcsc,
                "missing_lcsc_links": self.bom.missing_lcsc_links,
                "invalid_lcsc": self.bom.invalid_lcsc,
                "merge_suggestions": self.bom.merge_suggestions,
                "qty_mismatch": self.bom.qty_mismatch,
                "dnp_rows": self.bom.dnp_rows,
                "total_qty": self.bom.total_qty,
            },
            "cpl": None if not self.cpl else {
                "filename": self.cpl.filename,
                "rows": self.cpl.rows,
                "designators": self.cpl.designators,
                "outside_board": getattr(self.cpl, "outside_board", 0),
                "unit_suspect": self.cpl.unit_suspect,
            },
            "findings": [f.to_dict() for f in self.findings],
        }


MAX_TOTAL_BYTES = 512 * 1024 * 1024     # guard against zip bombs / wrong file
MAX_FILE_BYTES = 128 * 1024 * 1024


class PreflightError(Exception):
    """User-facing input error (clear message, no traceback)."""


def collect_files(path: str) -> list[tuple[str, bytes]]:
    """Return [(arcname, bytes)] from a zip file, a directory, or one file."""
    if os.path.isdir(path):
        out, total = [], 0
        for root, dirs, names in os.walk(path):
            dirs[:] = [d for d in dirs
                       if not d.startswith(".") and d != "__pycache__"]
            for n in sorted(names):
                if n.startswith("."):
                    continue
                full = os.path.join(root, n)
                size = os.path.getsize(full)
                total += size
                if total > MAX_TOTAL_BYTES:
                    raise PreflightError(
                        "文件夹总大小超过 512MB，确认选对了 Gerber 文件夹。")
                with open(full, "rb") as fh:
                    out.append((os.path.relpath(full, path), fh.read()))
        return out
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    lower = path.lower()
    if lower.endswith((".rar", ".7z")):
        raise PreflightError(
            "暂不支持 .rar/.7z，请先解压或重新打包成 .zip 再检查。")
    if lower.endswith(".zip") and not zipfile.is_zipfile(path):
        raise PreflightError(
            f"{os.path.basename(path)} 不是有效的 zip 文件（可能已损坏或"
            "其实是改了后缀的其他格式）。")
    if not zipfile.is_zipfile(path):
        # A single Gerber/drill/CSV file is a valid (if incomplete) input.
        if os.path.getsize(path) > MAX_FILE_BYTES:
            raise PreflightError("单个文件超过 128MB，确认选对了文件。")
        with open(path, "rb") as fh:
            return [(os.path.basename(path), fh.read())]
    try:
        with zipfile.ZipFile(path) as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            total = sum(i.file_size for i in infos)
            if total > MAX_TOTAL_BYTES:
                raise PreflightError(
                    f"压缩包解压后约 {total // 1048576}MB，超过 512MB 上限，"
                    "确认选对了下单包。")
            out = []
            for i in infos:
                if i.file_size > MAX_FILE_BYTES:
                    raise PreflightError(
                        f"包内文件 {i.filename} 超过 128MB，确认是否误打包。")
                try:
                    out.append((i.filename, zf.read(i)))
                except RuntimeError as e:      # encrypted entry
                    raise PreflightError(
                        f"压缩包已加密（{i.filename}），请提供未加密的 zip。") from e
            return out
    except zipfile.BadZipFile as e:
        raise PreflightError(f"不是有效的 zip 文件：{os.path.basename(path)}") from e


LAYER_ROLE_ALIASES = {
    "顶层铜": G.TOP_CU, "顶层铜箔": G.TOP_CU, "top_copper": G.TOP_CU,
    "底层铜": G.BOT_CU, "底层铜箔": G.BOT_CU, "bottom_copper": G.BOT_CU,
    "内层": G.INNER_CU, "内层铜": G.INNER_CU, "inner_copper": G.INNER_CU,
    "顶丝印": G.TOP_SILK, "顶层丝印": G.TOP_SILK, "top_silk": G.TOP_SILK,
    "底丝印": G.BOT_SILK, "底层丝印": G.BOT_SILK, "bottom_silk": G.BOT_SILK,
    "顶阻焊": G.TOP_MASK, "顶层阻焊": G.TOP_MASK, "top_mask": G.TOP_MASK,
    "底阻焊": G.BOT_MASK, "底层阻焊": G.BOT_MASK, "bottom_mask": G.BOT_MASK,
    "顶钢网": G.TOP_PASTE, "顶层钢网": G.TOP_PASTE, "top_paste": G.TOP_PASTE,
    "底钢网": G.BOT_PASTE, "底层钢网": G.BOT_PASTE, "bottom_paste": G.BOT_PASTE,
    "板框": G.OUTLINE, "板框/外形": G.OUTLINE, "外形": G.OUTLINE,
    "钻孔": G.DRILL, "drill": G.DRILL, "忽略": G.IGNORE, "ignore": G.IGNORE,
}


def normalize_layer_role(role: str) -> str:
    """Map the role labels shown by the UI to an internal layer constant."""
    value = str(role or "").strip()
    if value in LAYER_ROLE_ALIASES:
        return LAYER_ROLE_ALIASES[value]
    key = value.lower().replace("-", "_").replace(" ", "_")
    if key in LAYER_ROLE_ALIASES:
        return LAYER_ROLE_ALIASES[key]
    raise ValueError(f"未知图层角色：{role}")


def apply_layer_roles(gerbers: list[G.GerberInfo],
                      layer_roles: dict[str, str] | None) -> None:
    """Apply filename-to-role overrides in place, matching basename first."""
    if not layer_roles:
        return
    by_name = {str(k).replace("\\", "/"): v for k, v in layer_roles.items()}
    for g in gerbers:
        candidates = (g.filename, os.path.basename(g.filename))
        role = next((by_name[c] for c in candidates if c in by_name), None)
        if role is None:
            continue
        g.layer = normalize_layer_role(role)


def run_check(path: str, bom_path: str | None = None,
              cpl_path: str | None = None,
              layer_roles: dict[str, str] | None = None,
              profile: str | dict | None = None) -> Report:
    report = Report(source=os.path.basename(path.rstrip("/")) or path)
    report.profile = load_profile(profile)
    files = collect_files(path)
    report.file_count = len(files)
    _check_structure(report, files)

    gerbers: list[G.GerberInfo] = []
    drills: list[DrillInfo] = []
    bom_data = cpl_data = None
    for name, data in files:
        base = os.path.basename(name)
        lower = base.lower()
        if not data:
            report.add(FAIL, "文件结构", f"文件为空（0 字节）：{base}",
                       "空文件说明导出失败或打包出错，重新导出这一层。")
            continue
        # Gerber/Excellon are ASCII; latin-1 decode is fast and lossless here.
        head = data[:8000].decode("latin-1")
        # KiCad source boards are accepted directly and mapped to the same
        # lightweight Gerber-like geometry used by the existing checks.
        if lower.endswith(".kicad_pcb"):
            try:
                board = __import__("jlc_preflight.kicad", fromlist=["parse_kicad_pcb"]).parse_kicad_pcb(data.decode("utf-8", "replace"))
                gerbers.extend(to_gerber_infos(board))
                # Vias carry enough drill metadata for the existing hole/DFM
                # checks, while keeping the source board untouched.
                if board.get("vias"):
                    kd = DrillInfo(filename=base, units="mm")
                    for idx, via in enumerate(board["vias"], 1):
                        dia = float(via.get("drill") or 0)
                        if dia <= 0 or not via.get("at"):
                            continue
                        kd.tools[idx] = dia
                        kd.used_tools[idx] = 1
                        kd.holes.append((float(via["at"][0]), float(via["at"][1]), dia))
                        kd.hole_count += 1
                    if kd.hole_count:
                        drills.append(kd)
                # Through-hole footprint pads also carry drill metadata in a
                # source board. Fold them into the same approximate drill
                # stream used by the regular checks.
                fp_drills = [p for fp in board.get("footprints", [])
                             for p in fp.get("pads", []) if p.get("drill") and p.get("at")]
                if fp_drills:
                    kd = DrillInfo(filename=base + ":pads", units="mm")
                    for idx, pad in enumerate(fp_drills, 1):
                        dia = float(pad["drill"])
                        kd.tools[idx] = dia
                        kd.used_tools[idx] = 1
                        kd.holes.append((float(pad["at"][0]), float(pad["at"][1]), dia))
                        kd.hole_count += 1
                    drills.append(kd)
                report.add(INFO, "输入", "KiCad PCB 已近似导入",
                           "近似导入，建议仍导出Gerber复核。仅覆盖板框、常见焊盘/走线/过孔、区域轮廓和位号文本。")
                continue
            except Exception as exc:
                report.add(FAIL, "输入", f"KiCad PCB 解析失败：{base}", f"{type(exc).__name__}: {exc}")
                continue
        table_kind = detect_table_kind(base, data)
        if table_kind == "bom" and bom_data is None:
            bom_data = (base, data)
            continue
        if table_kind == "cpl" and cpl_data is None:
            cpl_data = (base, data)
            continue
        if G.looks_like_drill(head) or G.identify_layer(base, head) == G.DRILL:
            drills.append(parse_drill(base, data.decode("latin-1")))
        elif G.looks_like_gerber(head) or \
                os.path.splitext(lower)[1] in G.GERBER_EXTS:
            gerbers.append(G.parse_gerber(base, data.decode("latin-1")))
        elif os.path.splitext(lower)[1] in JUNK_EXTS:
            report.add(WARN, "文件结构", f"压缩包里有无关文件：{base}",
                       "下单包里混入图片/文档可能让工程审核误判，建议只保留 Gerber 与钻孔文件。")
        elif lower.endswith((".json", ".txt", ".md")):
            report.add(INFO, "文件结构", f"附带说明文件：{base}",
                       "一般无害；确认不是误放的设计源文件。")
        else:
            report.add(WARN, "文件结构", f"无法识别的文件：{base}",
                       "既不是 Gerber 也不是钻孔文件，确认是否误打包。")

    for label, pth, slot in (("BOM", bom_path, "bom"), ("CPL", cpl_path, "cpl")):
        if pth:
            if not os.path.exists(pth):
                raise FileNotFoundError(pth)
            with open(pth, "rb") as fh:
                data = fh.read()
            if slot == "bom":
                bom_data = (os.path.basename(pth), data)
            else:
                cpl_data = (os.path.basename(pth), data)

    apply_layer_roles(gerbers, layer_roles)
    _check_layers(report, gerbers)
    active_gerbers = [g for g in gerbers if g.layer != G.IGNORE]
    _check_units(report, active_gerbers)
    _check_dimensions(report, active_gerbers)
    _build_stencil_info(report, active_gerbers)
    _check_min_feature(report, active_gerbers)
    jlc_eda_package = any(os.path.basename(n).lower() == "flyingprobetesting.json"
                          for n, _ in files)
    _check_drill(report, drills, jlc_eda_package=jlc_eda_package)
    # Geometry checks are advisory and excluded from score deductions.
    _check_geometry_drc(report, active_gerbers)
    if bom_data:
        try:
            report.bom = parse_bom(*bom_data)
            _check_bom(report)
        except Exception as e:
            report.add(FAIL, "BOM", f"BOM 文件解析失败：{bom_data[0]}",
                       f"{type(e).__name__}: {e}。确认是 CSV/XLSX 且未损坏。")
            report.bom = None
    if cpl_data:
        try:
            report.cpl = parse_cpl(*cpl_data)
            _check_cpl(report)
        except Exception as e:
            report.add(FAIL, "CPL", f"坐标文件解析失败：{cpl_data[0]}",
                       f"{type(e).__name__}: {e}。确认是 CSV/XLSX 且未损坏。")
            report.cpl = None
    if report.bom and report.cpl:
        _check_bom_cpl_cross(report)
    _check_edge_clearance(report, active_gerbers)
    _check_silkscreen_over_pad(report, active_gerbers)
    report.free_prototype = free_prototype_eligibility(
        report.board_size_mm, report.layer_count)
    report.assembly = component_statistics(report.bom, report.cpl)
    # Gerber fiducials are often omitted from BOM/CPL. Pair a nominal 1 mm
    # round copper flash with a same-location mask opening so the DFA count
    # remains useful without requiring a FID* reference designator.
    dfa = report.assembly.get("dfa", {})
    if dfa.get("sampled"):
        report.add(INFO, "DFA", "DFA 几何检查使用了采样",
                   dfa.get("sampling_disclosure", "DFA 几何候选对达到上限，已抽样。"))
    fid_count = 0
    cu = [it for g in active_gerbers if g.layer in (G.TOP_CU, G.BOT_CU)
          for it in g.geometry if it and it[0] == "flash" and
          abs(float(it[3]) - 1.0) < 0.08 and abs(float(it[4]) - 1.0) < 0.08 and str(it[5]).upper() == "C"]
    masks = [it for g in active_gerbers if g.layer in (G.TOP_MASK, G.BOT_MASK)
             for it in g.geometry if it and it[0] == "flash"]
    # Fiducial matching is also a geometry query. Bucket mask flashes by a
    # 1mm grid so dense artwork cannot turn it into a copper×mask scan.
    mask_grid: dict[tuple[int, int], list[int]] = {}
    for mi, m in enumerate(masks):
        mask_grid.setdefault((math.floor(float(m[1])), math.floor(float(m[2]))), []).append(mi)
    fid_sampled = False
    for item in cu:
        ix, iy = math.floor(float(item[1])), math.floor(float(item[2]))
        candidates = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                candidates.extend(mask_grid.get((ix + dx, iy + dy), ()))
        if len(candidates) > 512:
            candidates = candidates[:512]
            fid_sampled = True
        if any(abs(float(item[1]) - float(masks[mi][1])) < 0.02 and
               abs(float(item[2]) - float(masks[mi][2])) < 0.02 and
               float(masks[mi][3]) >= 1.0 and float(masks[mi][4]) >= 1.0
               for mi in candidates):
            fid_count += 1
    if fid_count:
        dfa["fiducials"] = [{"designator": "Gerber FID", "x": float(x[1]), "y": float(x[2])}
                             for x in cu[:fid_count]]
        dfa["fiducial_warning"] = bool(report.assembly.get("total") and fid_count < 2)
        report.assembly["dfa"] = dfa
    if fid_sampled:
        dfa["sampled"] = True
        dfa["candidate_pair_cap"] = dfa.get("candidate_pair_cap", 200_000)
        dfa["sampling_disclosure"] = (
            dfa.get("sampling_disclosure", "") +
            " Fiducial 空间查询上限 512 个候选，已抽样。")
        report.assembly["dfa"] = dfa
    if dfa.get("sampled"):
        report.add(INFO, "DFA", "DFA 几何使用了采样",
                   dfa.get("sampling_disclosure", "几何采样上限已达到，结果为近似值。"))
    if dfa.get("fiducial_warning"):
        report.add(WARN, "DFA", "SMT 器件少于 2 个可识别 Fiducial",
                   "根据 CPL/BOM 或 Gerber 1mm 圆盘近似识别，嘉立创也可按工艺添加定位点。",
                   fix="建议在板角放置至少 2 个全局 Fiducial。")
    # DFA is advisory. Surface only high-confidence or explicitly enriched
    # checks in the headline list. Nominal package rectangles and polarity
    # marks remain in the structured assembly report for review.
    if report.cpl and dfa.get("cpl_overlaps"):
        report.add(WARN, "DFA", f"CPL 坐标重叠 {len(dfa['cpl_overlaps'])} 对",
                   "同面位号坐标相同或相距小于 0.1mm，可能是重复贴装记录。",
                   fix="回到坐标文件删除重复行并确认位号。")
    records = report.assembly.get("records", [])
    enriched = any(any(k in r for k in ("pad_areas", "paste_areas", "body_width", "body_height"))
                   for r in records)
    if enriched:
        for key, title, detail in (
            ("paste_ratio", "锡膏开口面积比异常", "仅在输入提供焊盘/开口面积时计算，结果为近似预警。"),
            ("tombstone", "立碑风险近似", "两焊盘面积或锡膏不对称超过 30%，仅作提醒。"),
            ("collisions", "器件间距/碰撞近似", "按 CPL 坐标和标称封装外形估算，需在 EDA 中复核。"),
        ):
            vals = dfa.get(key, [])
            if vals:
                report.add(WARN, "DFA", f"{title} {len(vals)} 项", detail,
                           fix="检查封装 courtyard、焊盘/钢网开口和旋转角度。")
    report.orientation_suggestions = report.assembly.get("orientation_recommendations", [])
    report.price_estimate = estimate_price(report.board_size_mm, report.layer_count,
                                           report.free_prototype)
    report.quote_facts = quote_facts(report.board_size_mm, report.layer_count,
                                     report.drill, report.assembly)
    report.order_checklist = _build_order_checklist(report, active_gerbers)
    return report


def _check_geometry_drc(report: Report, gerbers: list[G.GerberInfo]):
    """Run conservative geometry checks and add advisory DFM findings.

    DRC findings use category ``DFM`` which is excluded from score
    deductions.  This preserves the v1.0 score contract while exposing the
    measured values in text, HTML and JSON reports.
    """
    try:
        report.drc = run_drc(gerbers, report.drill, report.layer_count, report.profile)
    except Exception as exc:  # malformed artwork must not break preflight
        report.drc = {"error": f"{type(exc).__name__}: {exc}"}
        report.add(INFO, "DFM", "几何 DRC 未完成",
                   "Gerber 几何过于特殊，已跳过近似间距检查。请在 EDA DRC 中复核。")
        return
    for finding in findings_for_drc(report.drc):
        report.add(finding["level"], "DFM", finding["title"],
                   finding.get("detail", ""), finding.get("fix", ""))
    if report.drc.get("sampled"):
        report.add(INFO, "DFM", "几何 DRC 使用了采样",
                   report.drc.get("sampling_disclosure", "结果为近似值。"))


def write_order_package(output_path: str, source_path: str,
                        report: Report, bom_path: str | None = None,
                        cpl_path: str | None = None) -> str:
    """Write a tidy, local-only order package zip and return its path.

    Gerber/drill bytes are copied unchanged.  Optional BOM/CPL files are
    included as clearly named standalone files, alongside a Chinese checklist
    that records the current report summary.  No network access is performed.
    """
    files = collect_files(source_path)
    bom_data = cpl_data = None
    if bom_path:
        with open(bom_path, "rb") as fh:
            bom_data = (os.path.basename(bom_path), fh.read())
    if cpl_path:
        with open(cpl_path, "rb") as fh:
            cpl_data = (os.path.basename(cpl_path), fh.read())
    if not bom_data:
        for n, d in files:
            if any(k in os.path.basename(n).lower() for k in ("bom", "物料")):
                bom_data = (os.path.basename(n), d)
                break
    if not cpl_data:
        for n, d in files:
            low = os.path.basename(n).lower()
            if any(k in low for k in ("cpl", "pick", "place", "pos", "坐标", "贴片")):
                cpl_data = (os.path.basename(n), d)
                break
    used: set[str] = set()
    lines = ["jlc-preflight 下单包（本地整理）", "文件仅在本机整理，未上传任何服务器。", "",
             f"评分：{report.score}/100（{report.grade}）", ""]
    lines.append("文件检查清单：")
    lines.extend(f"- {'通过' if f.level != FAIL else '必改'}：{f.title}" for f in report.findings)
    if report.order_checklist:
        lines.append("")
        lines.append("嘉立创下单参数清单：")
        lines.extend("- " + item["item"] + "：" + item["value"] +
                     (("（" + item["note"] + "）") if item.get("note") else "")
                     for item in report.order_checklist)
    if report.stencil:
        card = report.stencil
        layers = ",".join(k for k, v in card.get("paste_layers", {}).items() if v) or "未检测到"
        lines.extend(["", "钢网信息卡：", f"- 钢网层：{layers}",
                      f"- 开口数量约：{card.get('aperture_count_approx', 0)} 个",
                      f"- 建议钢框：{card.get('suggested_frame', '未知')}（{card.get('frame', {}).get('basis', '')}）",
                      f"- {card.get('half_etch_note', '')}",
                      f"- {card.get('disclaimer', '')}"])
    lines.extend(["", "下单前必改：" + ("、".join(report.summary()["下单前必改"]) or "无")])
    risks = report.assembly.get("orientation_risks", []) if report.assembly else []
    if risks:
        lines.extend(["", "贴片方向风险清单（不做自动旋转纠正，请在嘉立创 SMT 预览核对）："])
        lines.extend(f"- 提醒 {x.get('designator', '')}：{x.get('reason', '')}" for x in risks)
        lines.append("极性/1脚方向以封装和 SMT 预览为准。")
    fp = report.free_prototype
    lines.extend(["", "免费打样资格（范围提示）：" +
                  {True: "在尺寸/层数范围内", False: "超出范围", None: "无法判断"}.get(fp.get("eligible"), "无法判断"),
                  fp.get("hint", ""),
                  "最终以嘉立创下单页与工程审核为准。"])
    # Preserve a source Gerber zip byte-for-byte when possible. For a folder
    # or single-file input create the equivalent child archive without
    # changing any member bytes.
    if os.path.isfile(source_path) and zipfile.is_zipfile(source_path):
        with open(source_path, "rb") as fh:
            raw_gerber_bytes = fh.read()
    else:
        raw_gerber = io.BytesIO()
        with zipfile.ZipFile(raw_gerber, "w", zipfile.ZIP_DEFLATED) as gz:
            for n, d in files:
                base = os.path.basename(n)
                if (bom_data and base == bom_data[0]) or (cpl_data and base == cpl_data[0]):
                    continue
                gz.writestr(n, d)
        raw_gerber_bytes = raw_gerber.getvalue()
    parent = os.path.dirname(os.path.abspath(output_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Gerber_原始下单包.zip", raw_gerber_bytes)
        if bom_data:
            ext = os.path.splitext(bom_data[0])[1] or ".csv"
            zf.writestr("BOM_物料清单" + ext, bom_data[1])
            lines.append("- BOM_物料清单" + ext)
            # Preserve the long-standing pack contents for ordinary BOMs.
            # Add the optional cleaned export when the parser found rows that
            # benefit from cleanup, such as DNP entries or merge groups.
            try:
                parsed_bom = parse_bom(*bom_data)
                cleaned = cleaned_bom_csv(parsed_bom).encode("utf-8-sig")
            except Exception:
                parsed_bom, cleaned = None, b""
            if cleaned and parsed_bom and (parsed_bom.dnp_rows or parsed_bom.merge_suggestions):
                zf.writestr("BOM_清理合并.csv", cleaned)
                lines.append("- BOM_清理合并.csv（排除 DNP，按值/封装/LCSC 合并建议）")
        else:
            lines.append("- 未找到 BOM（如需贴片请补充）")
        if cpl_data:
            ext = os.path.splitext(cpl_data[0])[1] or ".csv"
            zf.writestr("CPL_坐标文件" + ext, cpl_data[1])
            lines.append("- CPL_坐标文件" + ext)
            # Keep the original CPL untouched and provide a separate,
            # review-only orientation suggestion file when the experience
            # table matched at least one placement.
            if report.orientation_suggestions:
                zf.writestr("CPL_方向修正建议.csv", orientation_csv(report.assembly).encode("utf-8-sig"))
                lines.append("- CPL_方向修正建议.csv（社区经验值，须在 SMT 预览逐个确认）")
        else:
            lines.append("- 未找到 CPL（如需贴片请补充）")
        zf.writestr("下单说明.txt", "\n".join(lines) + "\n")
    return output_path


def _check_structure(report: Report, files: list[tuple[str, bytes]]):
    if not files:
        report.add(FAIL, "文件结构", "包里没有任何文件")
        return
    nested = [n for n, _ in files if "/" in n.strip("/")]
    top_dirs = {n.split("/")[0] for n in nested}
    if nested and len(top_dirs) == 1 and len(nested) == len(files):
        report.add(WARN, "文件结构",
                   f"所有文件都套在子文件夹「{next(iter(top_dirs))}/」里",
                   "嘉立创下单系统通常能处理，但部分入口只认根目录文件，建议把 Gerber 放在压缩包根目录。")
    elif nested:
        report.add(INFO, "文件结构", f"有 {len(nested)} 个文件在子文件夹中")
    names = [os.path.basename(n).lower() for n, _ in files]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        report.add(WARN, "文件结构", f"同名文件重复：{', '.join(dupes)}",
                   "同名重复容易让审核拿错版本，删掉旧的再打包。")


def _check_layers(report: Report, gerbers: list[G.GerberInfo]):
    by_kind: dict[str, list[str]] = {}
    for g in gerbers:
        by_kind.setdefault(g.layer, []).append(g.filename)
    report.layers = {G.LAYER_LABELS.get(k, k): v for k, v in by_kind.items()}

    inner = len(by_kind.get(G.INNER_CU, []))
    has_top, has_bot = G.TOP_CU in by_kind, G.BOT_CU in by_kind
    if has_top and has_bot:
        report.layer_count = 2 + inner
    elif has_top or has_bot:
        report.layer_count = 1 + inner
    if report.layer_count:
        report.add(INFO, "图层", f"识别为 {report.layer_count} 层板",
                   f"顶层铜箔 {len(by_kind.get(G.TOP_CU, []))}、内层 {inner}、"
                   f"底层铜箔 {len(by_kind.get(G.BOT_CU, []))}。嘉立创支持 1–64 层。")

    single = report.layer_count == 1
    export_fix = ("重新导出 Gerber 并勾选该层（立创EDA：文件→导出→Gerber；"
                  "KiCad：文件→绘制，勾选对应层）。")
    for kind, level, hint in [
        (G.TOP_CU, FAIL, "没有顶层铜箔无法生产，检查导出设置。"),
        (G.OUTLINE, FAIL, "缺板框层时嘉立创会按铜箔/丝印范围猜外形，尺寸容易出错，务必导出 Board Outline。"),
        (G.TOP_MASK, FAIL, "缺顶层阻焊，焊盘会被油墨盖住或整板无阻焊。"),
        (G.BOT_MASK, INFO if single else FAIL,
         "单层板无底层阻焊属正常。" if single else
         "缺底层阻焊，焊盘会被油墨盖住或整板无阻焊。"),
        (G.TOP_SILK, WARN, "没有顶层丝印，贴片和调试时找不到位号。"),
        (G.BOT_SILK, WARN, "没有底层丝印（底层无器件时可忽略）。"),
        (G.TOP_PASTE, WARN, "缺顶层钢网层：只打板不贴片可忽略，要 SMT 贴片必须有。"),
        (G.BOT_PASTE, WARN, "缺底层钢网层：底层无贴片器件可忽略。"),
    ]:
        if kind not in by_kind:
            if kind == G.BOT_CU:
                continue
            report.add(level, "图层", f"缺少{G.LAYER_LABELS[kind]}", hint,
                       fix=export_fix if level in (FAIL, WARN) else "")
    if report.layer_count and report.layer_count > 1 and report.layer_count % 2:
        report.add(WARN, "图层", f"识别为奇数层（{report.layer_count} 层）",
                   "常规板为偶数层，奇数层多半是漏导出一层内层或多放了文件。")
    if not has_bot and report.layer_count == 1:
        report.add(WARN, "图层", "只有单面铜箔（单层板）",
                   "确认是故意做单层板；双面板应同时有顶层和底层铜箔。")
    if by_kind.get(G.OTHER):
        report.add(INFO, "图层",
                   f"有 {len(by_kind[G.OTHER])} 个 Gerber 文件未识别图层",
                   f"{', '.join(by_kind[G.OTHER][:6])} —— 机械层/钻孔图等"
                   "未识别文件一般不影响生产，确认不是漏认的铜箔层。")
    for kind, names in by_kind.items():
        if kind not in (G.INNER_CU, G.OTHER) and len(names) > 1:
            report.add(WARN, "图层",
                       f"{G.LAYER_LABELS.get(kind, kind)}有 {len(names)} 个文件",
                       f"{', '.join(names)} —— 同一层多个文件容易混版，只保留最新一个。")
    present = [G.LAYER_LABELS[k] for k in
               (G.TOP_CU, G.BOT_CU, G.TOP_MASK, G.BOT_MASK, G.OUTLINE)
               if k in by_kind]
    if len(present) == 5:
        report.add(PASS, "图层", "关键图层齐全（铜箔/阻焊/板框）")


def _check_units(report: Report, gerbers: list[G.GerberInfo]):
    units = {g.units for g in gerbers if g.units}
    fmts = {g.fmt for g in gerbers if g.fmt}
    if len(units) > 1:
        report.add(WARN, "格式", "Gerber 单位不统一（mm 与 inch 混用）",
                   "混用单位是尺寸出错的常见原因，建议全部导出为 mm。",
                   fix="导出设置里单位统一选 mm 后重新导出全部层。")
    elif units:
        report.add(PASS, "格式", f"Gerber 单位统一为 {next(iter(units))}")
    if len(fmts) > 1:
        report.add(WARN, "格式", f"坐标格式不统一：{sorted(fmts)}",
                   "不同小数位混用一般能被识别，但建议统一导出设置。")
    if gerbers and not units:
        report.add(WARN, "格式", "Gerber 未声明单位（无 %MO）",
                   "无单位声明时按 mm 估算尺寸，导出时请开启单位声明。")
    no_x2 = [g.filename for g in gerbers if not g.has_x2]
    if gerbers and len(no_x2) == len(gerbers):
        report.add(INFO, "格式", "Gerber 无 X2 属性（%TF.FileFunction）",
                   "只能靠文件名识别图层；导出时开启 X2 属性可减少认错层。")


def _check_dimensions(report: Report, gerbers: list[G.GerberInfo]):
    outline = next((g for g in gerbers if g.layer == G.OUTLINE and g.bbox), None)
    ref = outline or next((g for g in gerbers if g.layer == G.TOP_CU and g.bbox), None)
    if not ref or not ref.bbox:
        report.add(WARN, "尺寸", "无法从 Gerber 坐标推算板子尺寸",
                   "板框层缺失或无坐标数据。")
        return
    w, h = ref.width_mm, ref.height_mm
    report.board_size_mm = (round(w, 2), round(h, 2))
    report.board_bbox_mm = tuple(round(v, 4) for v in ref.bbox)
    src = "板框层" if outline else "顶层铜箔（无板框时的估算）"
    report.add(INFO, "尺寸", f"板子尺寸约 {w:.1f} × {h:.1f} mm（按{src}坐标范围）",
               "坐标范围含线宽近似值，与下单填写尺寸差零点几毫米属正常。")
    if min(w, h) < 3:
        report.add(FAIL, "尺寸", f"板子最小边 {min(w, h):.2f}mm 小于嘉立创最小 3×3mm",
                   "FR4 最小成型尺寸 3×3mm，更小需拼板或改设计。",
                   fix="把小板拼成拼板（加工艺边/邮票孔）再下单。")
    if max(w, h) > 560 or min(w, h) > 460:
        report.add(WARN, "尺寸", "板子尺寸接近/超过嘉立创常规上限（约 560×460mm）",
                   "超大板需确认工艺与报价。")
    if outline and outline.bbox:
        for g in gerbers:
            if g.layer in (G.TOP_CU, G.BOT_CU) and g.bbox:
                over = max(outline.bbox[0] - g.bbox[0], g.bbox[2] - outline.bbox[2],
                           outline.bbox[1] - g.bbox[1], g.bbox[3] - outline.bbox[3])
                if over > 1.0:
                    report.add(WARN, "尺寸",
                               f"{G.LAYER_LABELS[g.layer]}超出板框约 {over:.1f}mm",
                               "铜箔超出板框会被铣掉，检查是否有器件/走线越界或板框画错。",
                               fix="把越界器件/走线移回板框内，或修正板框。")
                    break


def _check_min_feature(report: Report, gerbers: list[G.GerberInfo]):
    copper = [g for g in gerbers
              if g.layer in (G.TOP_CU, G.BOT_CU, G.INNER_CU)
              and g.min_draw_aperture_mm]
    if not copper:
        return
    smallest = min(g.min_draw_aperture_mm for g in copper)
    report.min_trace_mm = round(smallest, 3)
    layers = report.layer_count or 2
    # The active profile is an editable reference. Keep the multilayer JLC
    # public value for its default profile, while other profiles use their
    # declared minimum trace capability.
    profile_limit = float(report.profile.get("trace_mm", 0.10))
    limit = profile_limit if report.profile.get("name") != "嘉立创" else (0.10 if layers <= 2 else 0.09)
    if smallest < limit - 1e-9:
        report.add(WARN, "工艺", f"最细走线约 {smallest:.3f}mm，低于{report.profile.get('name','规则')}线宽下限 {limit}mm（估算）",
                   "按铜箔层最小圆形光圈估算；BGA 局部可到 3mil(0.076mm)，"
                   "若细线只在 BGA 区域可忽略，否则加粗或改 HDI 工艺。",
                   fix="把细线加粗到下限以上（EDA 设计规则里设最小线宽后重新布线）。")
    else:
        report.add(PASS, "工艺", f"最细走线约 {smallest:.3f}mm ≥ 下限 {limit}mm（估算）")


def _check_drill(report: Report, drills: list[DrillInfo],
                 jlc_eda_package: bool = False):
    if not drills:
        if jlc_eda_package:
            report.add(WARN, "钻孔", "包内无独立钻孔文件（检测到立创EDA下单包标记）",
                       "包里有 FlyingProbeTesting.json，属立创EDA导出的下单包，"
                       "嘉立创系统通常能识别；但若换到其他板厂或手动上传，"
                       "请确认钻孔信息是否齐全，必要时在立创EDA导出时勾选钻孔文件。")
        else:
            report.add(FAIL, "钻孔", "没有找到钻孔文件（Excellon .drl）",
                       "没有钻孔文件过孔和插件孔都做不出来。导出 Gerber 时确认勾选钻孔，"
                       "或检查钻孔文件是否漏打包。",
                       fix="导出 Gerber 时勾选钻孔文件（Excellon .drl）一起打包。")
        return
    # Merge without conflating tool numbers across files (PTH vs NPTH both
    # define their own T1...): rekey each file's tools into a fresh range.
    merged = DrillInfo(filename="+".join(d.filename for d in drills))
    offset = 0
    for d in drills:
        merged.hole_count += d.hole_count
        merged.slot_count += d.slot_count
        merged.holes.extend(d.holes)
        # Preserve routed-slot endpoints for the advisory DFM report.  The
        # merged drill object historically retained only counts and holes,
        # which made a valid G85 slot lose its length/diameter detail after
        # multiple Excellon files were combined.
        merged.slots.extend(d.slots)
        for t, dia in d.tools.items():
            merged.tools[offset + t] = dia
            if t in d.tool_types:
                merged.tool_types[offset + t] = d.tool_types[t]
            if t in d.slot_tools:
                merged.slot_tools[offset + t] = d.slot_tools[t]
        for t, n in d.used_tools.items():
            merged.used_tools[offset + t] = n
        offset += (max(d.tools) + 1) if d.tools else 100
    report.drill = merged
    report.drill_chart = aggregate_drill_chart(drills)
    if len(drills) > 1:
        report.add(INFO, "钻孔", f"共 {len(drills)} 个钻孔文件（金属化/非金属化分开属正常）")
    if merged.min_diameter is not None:
        report.add(INFO, "钻孔",
                   f"共 {merged.hole_count} 个孔，孔径 "
                   f"{merged.min_diameter:g}–{merged.max_diameter:g}mm"
                   + (f"，含 {merged.slot_count} 个槽孔"
                      if merged.slot_count else ""))
    hole_limit = float(report.profile.get("min_hole_mm", 0.15))
    if merged.min_diameter is not None and merged.min_diameter < hole_limit:
        report.add(FAIL, "钻孔", f"最小孔径 {merged.min_diameter:g}mm 小于{report.profile.get('name','规则')}机械钻下限 {hole_limit:g}mm",
                   "0.1mm 仅限 2–12 层且板厚 ≤1mm 的激光微孔（HDI）；"
                   "普通工艺请把孔径改到 ≥0.15mm（过孔推荐 0.2–0.3mm）。",
                   fix="改过孔内径到 0.2–0.3mm 后重新导出钻孔文件。")
    elif merged.min_diameter is not None and merged.min_diameter < 0.2:
        report.add(WARN, "钻孔", f"最小孔径 {merged.min_diameter:g}mm 偏小（<0.2mm）",
                   "能做但可能加价且断针风险高，过孔建议 ≥0.2mm。",
                   fix="过孔内径改到 ≥0.2mm 可省加价。")
    if merged.max_diameter is not None and merged.max_diameter > 6.3:
        report.add(WARN, "钻孔", f"最大孔径 {merged.max_diameter:g}mm 超过 6.3mm",
                   "大孔通常改铣槽/铣圆，确认下单选项。")
    if merged.hole_count == 0:
        report.add(WARN, "钻孔", "钻孔文件里解析到 0 个孔",
                   "确认钻孔文件格式（Excellon）与导出是否正确。")


def _check_bom(report: Report):
    bom = report.bom
    assert bom
    cols = bom.columns
    if "designator" not in cols:
        report.add(FAIL, "BOM", "BOM 缺少位号列（Designator/位号）",
                   f"识别到的列：{list(cols.values()) or '无'}")
        return
    report.add(INFO, "BOM", f"BOM 共 {bom.rows} 行、{len(bom.designators)} 个位号、总数量 {bom.total_qty}"
               + (f"（另有 {bom.dnp_rows} 行 DNP/不贴，已排除）" if bom.dnp_rows else ""))
    if "lcsc" not in cols:
        report.add(WARN, "BOM", "BOM 没有立创编号列（LCSC/JLCPCB Part #）",
                   "SMT 贴片需要立创商城编号匹配物料；只打板可忽略。",
                   fix="在立创商城按型号查编号填回 BOM，或在立创EDA里给器件绑定编号后重新导出。")
    elif bom.missing_lcsc:
        shown = "、".join(bom.missing_lcsc[:8])
        report.add(WARN, "BOM", f"{len(bom.missing_lcsc)} 行物料缺立创编号",
                   f"例如：{shown}。缺编号的料贴片时无法自动匹配，需手动选型或自备料。",
                   fix="逐行补立创编号；没有的料改为自备料并在下单时说明。")
        if bom.missing_lcsc_links:
            report.add(INFO, "BOM", "缺编号物料可打开立创商城搜索参考链接",
                       "；".join(f"{x['label']}：{x['url']}" for x in bom.missing_lcsc_links[:6]))
    else:
        report.add(PASS, "BOM", "BOM 每行都有立创编号")
    if bom.invalid_lcsc:
        shown = "；".join(f"{x.get('designator', '')}={x.get('code', '')}" for x in bom.invalid_lcsc[:6])
        report.add(WARN, "BOM", f"{len(bom.invalid_lcsc)} 行立创编号格式异常",
                   f"立创编号应为 C+数字，例如 C12345。示例：{shown}",
                   fix="核对 LCSC/JLCPCB Part # 列，修正为 C 开头的数字编号。")
    if bom.merge_suggestions:
        shown = "；".join(f"{x.get('value') or '空值'} / {x.get('footprint') or '空封装'}：{','.join(x.get('designators', [])[:8])}" for x in bom.merge_suggestions[:5])
        report.add(INFO, "BOM", f"发现 {len(bom.merge_suggestions)} 组同值同封装，可合并建议",
                   shown + "。清理导出后可减少重复物料行。")
    if "footprint" not in cols:
        report.add(WARN, "BOM", "BOM 缺少封装列（Footprint/封装）")
    if bom.qty_mismatch:
        report.add(WARN, "BOM", f"{len(bom.qty_mismatch)} 行数量与位号个数不一致",
                   "；".join(bom.qty_mismatch[:5]))
    if bom.duplicates:
        report.add(FAIL, "BOM", f"BOM 位号重复：{', '.join(bom.duplicates[:10])}",
                   "同一位号出现多次，贴片会冲突，检查导出是否合并了多份 BOM。",
                   fix="删掉重复行，确认 BOM 只导出一次、位号不重名。")


def _check_cpl(report: Report):
    cpl = report.cpl
    assert cpl
    cols = cpl.columns
    if "designator" not in cols:
        report.add(FAIL, "CPL", "坐标文件缺少位号列（Designator）")
        return
    missing = [f for f, label in (("x", "X 坐标"), ("y", "Y 坐标"),
                                  ("rotation", "旋转角度"), ("layer", "层/面"))
               if f not in cols]
    if missing:
        report.add(WARN, "CPL", f"坐标文件缺少列：{'、'.join(missing)}",
                   "嘉立创 SMT 需要位号、坐标、角度、层四要素。",
                   fix="重新导出坐标文件并勾选全部列（立创EDA：导出→坐标文件）。")
    report.add(INFO, "CPL",
               f"坐标文件共 {len(cpl.designators)} 个位号"
               f"（顶层 {cpl.top_count}、底层 {cpl.bottom_count}）")
    if cpl.missing_rotation:
        report.add(WARN, "CPL", f"{cpl.missing_rotation} 行缺旋转角度")
    if cpl.duplicates:
        report.add(FAIL, "CPL", f"坐标文件位号重复：{', '.join(cpl.duplicates[:10])}",
                   "同一位号两个坐标，贴片机会重复贴或报错。",
                   fix="检查 PCB 里是否有重名位号，改名后重新导出坐标。")
    if cpl.unit_suspect:
        report.add(WARN, "CPL", "坐标文件可能使用 mil/inch 单位",
                   cpl.unit_hint or "坐标单位可能与板框单位不一致，容易导致贴片偏移。",
                   fix="在 EDA 导出坐标时选择 mm，并确认坐标原点与板框一致。")
    if cpl.coordinates and report.board_bbox_mm:
        x0, y0, x1, y1 = report.board_bbox_mm
        # Keep a small tolerance for pad centres close to the routed edge.
        outside = [(d, x, y) for d, x, y in cpl.coordinates
                   if x < x0 - 0.5 or x > x1 + 0.5 or y < y0 - 0.5 or y > y1 + 0.5]
        cpl.outside_board = len(outside)  # type: ignore[attr-defined]
        if outside:
            shown = "、".join(f"{d}({x:g},{y:g})" for d, x, y in outside[:6])
            report.add(WARN, "CPL", f"{len(outside)} 个坐标在板框外",
                       f"例如：{shown}。常见原因是坐标原点或单位选错，贴片会整体偏移。",
                       fix="在 EDA 中将坐标原点设为板框左下角，单位统一为 mm 后重新导出 CPL。")


def _check_bom_cpl_cross(report: Report):
    bom_set, cpl_set = set(report.bom.designators), set(report.cpl.designators)
    only_cpl = sorted(cpl_set - bom_set)
    only_bom = sorted(bom_set - cpl_set)
    if only_cpl:
        report.add(FAIL, "BOM×CPL", f"{len(only_cpl)} 个位号在坐标文件里有、BOM 里没有",
                   f"例如：{', '.join(only_cpl[:10])}。贴片机找不到料，检查两份文件是否同一次导出。",
                   fix="BOM 和坐标文件同一次重新导出，别混用旧版本。")
    if only_bom:
        report.add(WARN, "BOM×CPL", f"{len(only_bom)} 个位号在 BOM 里有、坐标文件里没有",
                   f"例如：{', '.join(only_bom[:10])}。可能是手焊/插件料，确认是否需要贴片。",
                   fix="手焊料在 BOM 备注里标明；要贴的补进坐标文件。")
    if not only_cpl and not only_bom and bom_set:
        report.add(PASS, "BOM×CPL", "BOM 与坐标文件位号完全对齐")


def _edge_distance(x: float, y: float, bbox) -> float:
    """Distance from a point to the nearest bbox edge (negative if outside)."""
    return min(x - bbox[0], bbox[2] - x, y - bbox[1], bbox[3] - y)


def _copper_edge_clearance(gerbers, bbox) -> float | None:
    """Approx min copper-to-board-edge distance via geometry sampling."""
    best = None
    for g in gerbers:
        if g.layer not in (G.TOP_CU, G.BOT_CU, G.INNER_CU):
            continue
        for item in g.geometry:
            if item[0] == "seg":
                _, x1, y1, x2, y2, w = item
                length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
                steps = max(1, min(40, int(length / 1.0)))
                for i in range(steps + 1):
                    t = i / steps
                    d = _edge_distance(x1 + (x2 - x1) * t,
                                       y1 + (y2 - y1) * t, bbox) - w / 2
                    best = d if best is None else min(best, d)
            elif item[0] == "flash":
                _, x, y, w, h, _shape = item
                d = _edge_distance(x, y, bbox) - max(w, h) / 2
                best = d if best is None else min(best, d)
            elif item[0] == "region":
                for x, y in item[1]:
                    d = _edge_distance(x, y, bbox)
                    best = d if best is None else min(best, d)
    return best


def _check_edge_clearance(report: Report, gerbers: list[G.GerberInfo]):
    """Copper/drill distance to board edge + outline closure (approx).

    Uses the outline bbox, so non-rectangular boards get an estimate, not
    an exact measurement. Warnings only — never 必改 — because edge
    connectors / flex boards legitimately run copper to the edge.
    """
    outline = next((g for g in gerbers if g.layer == G.OUTLINE and g.bbox),
                   None)
    if not outline:
        return
    bbox = outline.bbox
    copper_d = _copper_edge_clearance(gerbers, bbox)
    edge_limit = float(report.profile.get("edge_mm", 0.2))
    if copper_d is not None:
        if copper_d < edge_limit:
            report.add(WARN, "工艺",
                       f"铜箔到板边距离约 {max(copper_d, 0):.2f}mm，"
                       f"小于{report.profile.get('name','规则')}建议值 {edge_limit:g}mm（估算）",
                       "铜太靠近板边铣切时容易露铜/毛刺；金手指、"
                       "邮票孔、软板等故意贴边的设计可忽略。",
                       fix=f"把贴边走线/铺铜内缩 ≥{edge_limit:g}mm（立创EDA/KiCad 里改铺铜边距或走线）。")
        else:
            report.add(PASS, "工艺",
                       f"铜箔到板边距离约 {copper_d:.2f}mm ≥ 建议值 {edge_limit:g}mm（估算）")
    if report.drill and report.drill.holes:
        drill_d = min(_edge_distance(x, y, bbox) - dia / 2
                      for x, y, dia in report.drill.holes)
        if drill_d < 0.3:
            report.add(WARN, "钻孔",
                       f"有钻孔距板边约 {max(drill_d, 0):.2f}mm，"
                       "小于建议值 0.3mm（估算）",
                       "孔太靠边容易破边/崩孔；邮票孔、半孔等故意"
                       "贴边的设计可忽略。",
                       fix="把贴边孔向内移 ≥0.3mm，或确认是邮票孔/半孔工艺。")
        else:
            report.add(PASS, "钻孔",
                       f"钻孔距板边最小约 {drill_d:.2f}mm ≥ 建议值 0.3mm（估算）")
    # Outline closure: count segment endpoints that have no partner.
    degree: dict[tuple[int, int], int] = {}
    seg_count = 0
    for item in outline.geometry:
        if item[0] == "seg":
            seg_count += 1
            for x, y in ((item[1], item[2]), (item[3], item[4])):
                key = (round(x * 50), round(y * 50))   # 0.02mm grid
                degree[key] = degree.get(key, 0) + 1
        elif item[0] == "region":
            seg_count += len(item[1])
    open_ends = sum(1 for v in degree.values() if v % 2 == 1)
    if seg_count >= 3 and open_ends >= 2:
        report.add(WARN, "板框",
                   f"板框可能未闭合：{open_ends} 个端点未连接（粗检）",
                   "板框不闭合时嘉立创可能按坐标范围猜外形或打回；"
                   "含内开槽/多块拼板的板框若每块都闭合可忽略。",
                   fix="在 EDA 里检查板框线条首尾相连（立创EDA：板框层逐段看端点；KiCad：Edge.Cuts 闭合轮廓）。")
    elif seg_count >= 3:
        report.add(PASS, "板框", "板框轮廓闭合（粗检）")


def _segment_intersects_rect(x1: float, y1: float, x2: float, y2: float,
                             rect: tuple[float, float, float, float]) -> bool:
    """Liang-Barsky segment/axis-aligned rectangle intersection."""
    xmin, ymin, xmax, ymax = rect
    dx, dy = x2 - x1, y2 - y1
    p = (-dx, dx, -dy, dy)
    q = (x1 - xmin, xmax - x1, y1 - ymin, ymax - y1)
    u0, u1 = 0.0, 1.0
    for pi, qi in zip(p, q):
        if abs(pi) < 1e-12:
            if qi < 0:
                return False
            continue
        t = qi / pi
        if pi < 0:
            if t > u1:
                return False
            u0 = max(u0, t)
        else:
            if t < u0:
                return False
            u1 = min(u1, t)
    return u0 <= u1


def _segment_point_distance(x1: float, y1: float, x2: float, y2: float,
                            px: float, py: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) /
                     (dx * dx + dy * dy)))
    qx, qy = x1 + t * dx, y1 + t * dy
    return ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5


def detect_silkscreen_over_pad(gerbers: list[G.GerberInfo],
                               silk_limit_mm: float = 0.10) -> dict:
    """Find conservative top/bottom silkscreen ink/copper-pad crossings.

    Copper traces are intentionally excluded. Only pad flashes are checked,
    which avoids flagging labels that cross a routed track.  A line is
    expanded by half its parsed aperture width and a flash by its nominal
    rectangle. Geometry is approximate because Gerber macros and arcs are
    represented by the shared lightweight parser.
    """
    by_layer: dict[str, list[G.GerberInfo]] = {}
    for g in gerbers:
        by_layer.setdefault(g.layer, []).append(g)
    found: list[dict[str, float | str]] = []
    pairs = ((G.TOP_SILK, G.TOP_CU, "top"), (G.BOT_SILK, G.BOT_CU, "bottom"))
    # Require a visible 0.10 mm penetration. This keeps deliberate outlines
    # around mounting holes from becoming false positives while still catching
    # text/strokes that actually sit on a pad.
    try:
        tol = max(0.01, float(silk_limit_mm))
    except (TypeError, ValueError):
        tol = 0.10
    for silk_kind, cu_kind, side in pairs:
        silks = by_layer.get(silk_kind, [])
        coppers = by_layer.get(cu_kind, [])
        if not silks or not coppers:
            continue
        pads: list[tuple[float, float, float, float, str]] = []
        for cu in coppers:
            for item in cu.geometry:
                if item and item[0] == "flash":
                    _, x, y, w, h, _shape = item
                    # Keep a minimum parsed size for old Gerbers that omit
                    # aperture dimensions, but do not invent a large pad.
                    w, h = max(float(w), 0.01), max(float(h), 0.01)
                    pads.append((float(x) - w / 2, float(y) - h / 2,
                                 float(x) + w / 2, float(y) + h / 2,
                                 str(_shape).upper()))
        for silk in silks:
            for item in silk.geometry:
                if not item:
                    continue
                if item[0] == "flash":
                    _, x, y, w, h, _shape = item
                    ink = (float(x) - float(w) / 2, float(y) - float(h) / 2,
                           float(x) + float(w) / 2, float(y) + float(h) / 2)
                    for p in pads:
                        if (min(ink[2], p[2]) - max(ink[0], p[0]) >= tol and
                                min(ink[3], p[3]) - max(ink[1], p[1]) >= tol):
                            found.append({"side": side, "x": float(x), "y": float(y)})
                            break
                elif item[0] == "seg":
                    _, x1, y1, x2, y2, width = item
                    half = max(float(width) / 2, 0.01) + tol
                    for p in pads:
                        cx, cy = (p[0] + p[2]) / 2, (p[1] + p[3]) / 2
                        # Flag only a clear crossing near the pad centre.
                        # This intentionally misses grazing strokes and keeps
                        # decorative component outlines from false positives.
                        centre_limit = min(0.05, max(0.01, 0.25 * min(p[2] - p[0], p[3] - p[1]) - half))
                        crossed = _segment_point_distance(
                            float(x1), float(y1), float(x2), float(y2), cx, cy) <= centre_limit
                        if crossed:
                            found.append({"side": side,
                                          "x": round((float(x1) + float(x2)) / 2, 4),
                                          "y": round((float(y1) + float(y2)) / 2, 4)})
                            break
                elif item[0] == "region":
                    pts = item[1]
                    if not pts:
                        continue
                    ink = (min(p[0] for p in pts), min(p[1] for p in pts),
                           max(p[0] for p in pts), max(p[1] for p in pts))
                    for p in pads:
                        if (min(ink[2], p[2]) - max(ink[0], p[0]) >= tol and
                                min(ink[3], p[3]) - max(ink[1], p[1]) >= tol):
                            found.append({"side": side,
                                          "x": round((ink[0] + ink[2]) / 2, 4),
                                          "y": round((ink[1] + ink[3]) / 2, 4)})
                            break
    # Multiple silk strokes commonly form one character. Keep markers useful
    # by de-duplicating nearby hits while preserving the count of locations.
    unique: list[dict] = []
    for hit in found:
        if not any(hit["side"] == old["side"] and
                   abs(float(hit["x"]) - float(old["x"])) < 0.1 and
                   abs(float(hit["y"]) - float(old["y"])) < 0.1 for old in unique):
            unique.append(hit)
    return {"count": len(unique), "locations": unique,
            "threshold_mm": tol, "sides": sorted({str(x["side"]) for x in unique})}


def _check_silkscreen_over_pad(report: Report, gerbers: list[G.GerberInfo]):
    result = detect_silkscreen_over_pad(
        gerbers, report.profile.get("silk_mm", 0.10))
    report.silkscreen_over_pad = result
    if not result.get("count"):
        return
    count = int(result["count"])
    shown = "、".join(f"{x['side']}({x['x']:g},{x['y']:g})"
                      for x in result.get("locations", [])[:6])
    report.add(WARN, "DFM", f"丝印压到焊盘：约 {count} 处",
               f"位置示例：{shown}。丝印油墨盖住焊盘会影响焊接/贴片可靠性；"
               "这是保守的几何粗检，仍需在 EDA 和嘉立创预览确认。",
               fix="移动丝印文字/外框，或在 EDA 开启丝印避让焊盘（silkscreen clearance）后重新导出。")


def _build_stencil_info(report: Report, gerbers: list[G.GerberInfo]) -> None:
    """Populate the approximate stencil planning card from paste Gerbers."""
    paste = [g for g in gerbers if g.layer in (G.TOP_PASTE, G.BOT_PASTE)]
    layers = [("top" if g.layer == G.TOP_PASTE else "bottom") for g in paste]
    apertures = sum(int(getattr(g, "flash_count", 0) or 0) for g in paste)
    # Filled regions and draws can represent paste apertures too. Count them
    # conservatively when flashes are absent.
    apertures += sum(sum(1 for x in getattr(g, "geometry", []) if x and x[0] == "region") for g in paste)
    report.stencil = stencil_info_card(paste_layers=layers,
                                       aperture_count=apertures,
                                       board_size_mm=report.board_size_mm)
    if paste:
        layer_text = "、".join(dict.fromkeys(layers))
        report.add(INFO, "钢网", f"检测到{layer_text}钢网层，开口约 {apertures} 个",
                   report.stencil.get("half_etch_note", "") + " " + report.stencil.get("disclaimer", ""))


def _build_order_checklist(report: Report,
                           gerbers: list[G.GerberInfo]) -> list[dict]:
    """「嘉立创下单参数清单」: what to select on the JLC order page.

    Suggestions only — no price estimation, no fake numbers.
    """
    kinds = {g.layer for g in gerbers}
    items: list[dict] = []

    def put(item, value, note=""):
        items.append({"item": item, "value": value, "note": note})

    layers = report.layer_count
    put("层数", f"{layers} 层" if layers else "未能识别（先补齐铜箔层）")
    if report.board_size_mm:
        w, h = report.board_size_mm
        put("板子尺寸", f"{w:g} × {h:g} mm",
            "按下单页要求填单板尺寸；与实际差零点几毫米时以板框为准")
        small = max(w, h) < 50
    else:
        put("板子尺寸", "未能推算（缺板框）")
        small = False
    fp = report.free_prototype or free_prototype_eligibility(
        report.board_size_mm, report.layer_count)
    if fp.get("eligible") is True:
        put("免费打样资格（尺寸/层数）", "在范围内",
            "≤100×100mm、1–6 层；还需 FR-4、表面处理券种（OSP/沉金）和可用优惠券")
    elif fp.get("eligible") is False:
        put("免费打样资格（尺寸/层数）", "超出范围",
            fp.get("hint", "缩小到 10cm 内可走免费打样；最终以官网最新规则为准"))
    else:
        put("免费打样资格（尺寸/层数）", "无法判断",
            fp.get("hint", "补齐板框和铜箔层后再确认；最终以官网最新规则为准"))
    put("免费券提醒", "每月 2 张，券有效期 30 天",
        "上月付费 PCB 订单少于 ¥20 时仅限原生立创EDA 的 EDA 专用券；请到官网领取并以最新规则为准")
    if report.drill and report.drill.min_diameter is not None:
        put("最小孔径", f"{report.drill.min_diameter:g} mm",
            "过孔推荐 0.2–0.3mm；<0.15mm 需 HDI 激光微孔")
    else:
        put("最小孔径", "无钻孔文件")
    if report.min_trace_mm:
        put("最小线宽（估算）", f"{report.min_trace_mm:g} mm",
            "1oz 铜厚下限：双面板 0.10mm / 多层板 0.09mm")
    if layers and layers <= 2 and small:
        put("建议板厚", "1.6mm（常规）；小板也可 1.0/1.2mm",
            "薄板更轻更便宜，但刚性下降；有插件/外壳配合时先确认")
    elif layers and layers >= 4:
        put("建议板厚", "1.6mm", "多层板 1.6mm 最常规，阻抗控制另选叠层")
    else:
        put("建议板厚", "1.6mm", "最常规、性价比最高")
    put("铜厚", "1oz（常规）",
        "大电流/散热需求再选 2oz；注意 2oz 线宽线距下限会变大")
    put("表面处理", "无铅喷锡（常规）/ 沉金（细间距焊盘）",
        "QFN/BGA 等细间距或金手指建议沉金，平整度更好")
    put("阻焊/丝印颜色", "绿油白字（默认最快最便宜）",
        "黑/白/蓝等颜色通常加价或延长交期")
    if small:
        put("拼板", "小板建议拼板或加工艺边",
            "单边 <50mm 时 SMT 贴片通常需要工艺边/拼板")
    else:
        put("拼板", "单板下单即可", "批量贴片时再考虑拼板提效")
    if report.bom and report.cpl:
        missing = len(report.bom.missing_lcsc)
        put("SMT 贴片资料", "BOM + 坐标文件齐全",
            f"缺立创编号 {missing} 行，贴片前需补齐或手动选型"
            if missing else "立创编号齐全，可直接走 SMT 流程")
    elif report.bom or report.cpl:
        put("SMT 贴片资料", "只有 " + ("BOM" if report.bom else "坐标文件"),
            "SMT 需要 BOM + 坐标文件两份，缺一份补齐再下单")
    else:
        put("SMT 贴片资料", "未提供 BOM/坐标文件",
            "只打板可忽略；要贴片需另备 BOM + CPL")
    if G.TOP_PASTE not in kinds and G.BOT_PASTE not in kinds:
        put("钢网层", "未检测到", "SMT 贴片需要钢网层，确认导出已勾选")
    elif report.stencil:
        card = report.stencil
        present = ",".join(k for k, v in card.get("paste_layers", {}).items() if v) or "未知"
        put("钢网信息", f"{present}，开口约 {card.get('aperture_count_approx', 0)} 个",
            f"建议钢框 {card.get('suggested_frame', '未知')}；{card.get('half_etch_note', '')}")
    return items
