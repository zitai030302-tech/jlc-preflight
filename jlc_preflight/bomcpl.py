"""BOM / CPL (pick & place) parsing: CSV and minimal XLSX via stdlib."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from urllib.parse import quote
from dataclasses import dataclass, field
from collections import defaultdict
from xml.etree import ElementTree


def decode_bytes(data: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", "replace")


def read_table(filename: str, data: bytes) -> list[dict[str, str]]:
    """Return rows as dicts keyed by original header text."""
    if filename.lower().endswith(".xlsx"):
        rows = _read_xlsx(data)
    else:
        text = decode_bytes(data)
        # Strip comment lines (KiCad .pos starts with "# ...").
        lines = []
        for ln in text.splitlines():
            stripped = ln.lstrip()
            if stripped.startswith("#"):
                # KiCad .pos header itself starts with "# Ref Val ...".
                content = stripped.lstrip("#").strip()
                if re.search(r"\b(ref|designator|posx)\b", content, re.I):
                    lines.append(content)
                continue
            lines.append(ln)
        sample = "\n".join(lines[:20])
        first = next((ln for ln in lines if ln.strip()), "")
        if not any(c in first for c in ",\t;") and len(first.split()) >= 4:
            # Whitespace-delimited table (Altium pick-place report).
            # "Mid X"/"Mid Y"/"Ref X" contain spaces; normalise them first.
            norm = re.sub(r"\b(Mid|Ref|Pad) ([XY])\b", r"\1_\2",
                          "\n".join(lines), flags=re.I)
            rows = [ln.split() for ln in norm.splitlines() if ln.strip()]
        else:
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
            except csv.Error:
                dialect = csv.excel
            rows = list(csv.reader(io.StringIO("\n".join(lines)), dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return []
    # Header = first row containing a recognisable keyword, else first row.
    header_idx = 0
    for i, r in enumerate(rows[:10]):
        joined = " ".join(r).lower()
        if any(k in joined for k in ("designator", "位号", "comment", "footprint",
                                      "封装", "quantity", "数量", "rotation",
                                      "mid x", "mid_x", "posx", "layer", "rot")) \
                or re.search(r"\bref\b", joined):
            header_idx = i
            break
    header = [h.strip() for h in rows[header_idx]]
    out = []
    for r in rows[header_idx + 1:]:
        out.append({header[i]: (r[i].strip() if i < len(r) else "")
                    for i in range(len(header))})
    return out


def _read_xlsx(data: bytes) -> list[list[str]]:
    zf = zipfile.ZipFile(io.BytesIO(data))
    shared: list[str] = []
    if "xl/sharedStrings.xml" in zf.namelist():
        root = ElementTree.fromstring(zf.read("xl/sharedStrings.xml"))
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        for si in root.findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter()
                                  if t.tag.endswith("}t")))
    sheet_name = next((n for n in zf.namelist()
                       if re.match(r"xl/worksheets/sheet\d+\.xml", n)), None)
    if not sheet_name:
        return []
    root = ElementTree.fromstring(zf.read(sheet_name))
    rows: list[list[str]] = []
    for row in root.iter():
        if not row.tag.endswith("}row"):
            continue
        cells: dict[int, str] = {}
        for c in row:
            if not c.tag.endswith("}c"):
                continue
            ref = c.get("r", "")
            col = 0
            for ch in re.match(r"[A-Z]+", ref).group(0) if re.match(r"[A-Z]+", ref) else "":
                col = col * 26 + (ord(ch) - 64)
            v = next((e.text for e in c if e.tag.endswith("}v")), None)
            if c.get("t") == "s" and v is not None:
                v = shared[int(v)] if int(v) < len(shared) else ""
            elif c.get("t") == "inlineStr":
                v = "".join(t.text or "" for t in c.iter() if t.tag.endswith("}t"))
            cells[col - 1] = v or ""
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return rows


_COLUMN_RULES: list[tuple[str, list[str]]] = [
    ("designator", ["designator", "位号", "refdes", "reference", "标号", "ref"]),
    ("quantity", ["quantity", "qty", "数量", "用量"]),
    ("value", ["comment", "value", "值", "型号", "规格", "description", "描述"]),
    ("footprint", ["footprint", "封装", "package"]),
    ("lcsc", ["lcsc", "立创编号", "立创商城", "jlcpcb part", "supplier part",
              "供应商编号", "供应商料号", "嘉立创编号", "物料编号", "料号"]),
    ("layer", ["layer", "side", "贴装层", "层", "面别"]),
    ("rotation", ["rotation", "rotate", "rot", "角度", "旋转"]),
    ("x", ["mid x", "mid_x", "posx", "pos x", "x坐标", "center-x", "center x"]),
    ("y", ["mid y", "mid_y", "posy", "pos y", "y坐标", "center-y", "center y"]),
]


def map_columns(headers: list[str]) -> dict[str, str]:
    """Map logical field -> actual header (first match wins, exact-ish first)."""
    mapping: dict[str, str] = {}
    lowered = {h: h.lower().strip() for h in headers}
    for field_name, keys in _COLUMN_RULES:
        for h, low in lowered.items():
            if h in mapping.values():
                continue
            if any((low == k or low.startswith(k))
                   and not (k in ("ref", "rot") and low not in (k, "reference",
                                                                "rotation"))
                   for k in keys):
                mapping[field_name] = h
                break
        if field_name not in mapping:
            for h, low in lowered.items():
                if h in mapping.values():
                    continue
                if any(k in low for k in keys if len(k) > 3 or k in
                       ("位号", "数量", "封装", "角度", "旋转", "料号")):
                    mapping[field_name] = h
                    break
    # bare "x"/"y" headers for CPL
    for axis in ("x", "y"):
        if axis not in mapping:
            for h, low in lowered.items():
                if low == axis and h not in mapping.values():
                    mapping[axis] = h
    return mapping


def detect_table_kind(filename: str, data: bytes) -> str | None:
    """Best-effort identify a BOM or CPL table from name and headers.

    Order archives frequently contain files exported with generic names such
    as ``components.csv`` or ``positions.csv``.  Relying on the basename alone
    silently drops those files from checks and revision diffs, so use the
    normalized header map as a fallback.  The function deliberately returns
    ``None`` for ordinary CSV/text files without a designator column.
    """
    low = filename.lower()
    ext = low.rsplit(".", 1)[-1] if "." in low else ""
    if ext not in {"csv", "xlsx", "txt", "pos"}:
        return None
    if any(k in low for k in ("bom", "物料")):
        return "bom"
    if any(k in low for k in ("cpl", "pick", "place", "pos", "坐标", "贴片", "placement")):
        return "cpl"
    try:
        rows = read_table(filename, data)
        if not rows:
            return None
        cols = map_columns(list(rows[0].keys()))
    except Exception:
        return None
    if "designator" not in cols:
        return None
    # Coordinates, layer and rotation are characteristic of pick-and-place.
    if any(k in cols for k in ("x", "y", "layer", "rotation")):
        return "cpl"
    # BOMs generally have at least one part metadata column.  Treat a table
    # with only a designator column as unknown to avoid swallowing notes.
    if any(k in cols for k in ("value", "footprint", "lcsc", "quantity")):
        return "bom"
    return None


def split_designators(cell: str) -> list[str]:
    parts = re.split(r"[,;、\s]+", cell.strip())
    return [p for p in parts if p]


@dataclass
class BomInfo:
    filename: str
    rows: int = 0
    columns: dict[str, str] = field(default_factory=dict)
    designators: list[str] = field(default_factory=list)
    missing_lcsc: list[str] = field(default_factory=list)
    qty_mismatch: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    total_qty: int = 0
    dnp_rows: int = 0
    # Search-only links for rows without an LCSC number.  No network request
    # is made by the checker.  Keeping the value/package pair lets the report
    # offer a useful one-click reference for students.
    missing_lcsc_links: list[dict[str, str]] = field(default_factory=list)
    # LCSC numbers are validated conservatively as C followed by digits.
    invalid_lcsc: list[dict[str, str]] = field(default_factory=list)
    # Rows sharing value + footprint can often be merged in a cleaned BOM.
    merge_suggestions: list[dict[str, object]] = field(default_factory=list)
    # Normalised BOM metadata used by placement statistics.
    components: list[dict[str, str]] = field(default_factory=list)


@dataclass
class CplInfo:
    filename: str
    rows: int = 0
    columns: dict[str, str] = field(default_factory=dict)
    designators: list[str] = field(default_factory=list)
    top_count: int = 0
    bottom_count: int = 0
    missing_rotation: int = 0
    duplicates: list[str] = field(default_factory=list)
    coordinates: list[tuple[str, float, float]] = field(default_factory=list)
    unit_suspect: bool = False
    unit_hint: str = ""
    outside_board: int = 0
    # Normalised placement rows used by placement statistics/renderers.
    placements: list[dict[str, str]] = field(default_factory=list)


def is_valid_lcsc_code(value: object) -> bool:
    """Return whether *value* is a canonical LCSC code such as ``C12345``.

    Blank values are treated as missing, therefore return ``False``.  The
    checker never contacts LCSC and does not attempt to verify that a code
    exists in the catalogue.
    """
    return bool(re.fullmatch(r"C\d+", str(value or "").strip(), re.I))


def parse_lcsc_code(value: object) -> str | None:
    """Normalize a user-entered LCSC code, returning ``None`` when invalid."""
    text = str(value or "").strip().upper()
    return text if re.fullmatch(r"C\d+", text) else None


# Compatibility aliases useful to integrations and the browser mirror.
validate_lcsc_code = is_valid_lcsc_code
valid_lcsc_code = is_valid_lcsc_code


def lcsc_search_url(keyword: str) -> str:
    """Build a local-only reference link for a missing LCSC number."""
    return "https://so.szlcsc.com/global.html?k=" + quote(str(keyword or ""), safe="")


def _is_dnp_row(blob: str, designators: list[str], quantity: int) -> bool:
    """Recognise common do-not-populate markers in a BOM row."""
    text = str(blob or "").lower()
    return bool(designators and (
        quantity == 0 or re.search(r"\bdnp\b|(?:^|[^a-z])n/?c(?:$|[^a-z])|不贴|空贴|不装|不焊|不安装|do\s*not\s*populate", text)
    ))


def parse_bom(filename: str, data: bytes) -> BomInfo:
    rows = read_table(filename, data)
    info = BomInfo(filename=filename, rows=len(rows))
    if not rows:
        return info
    info.columns = map_columns(list(rows[0].keys()))
    seen: dict[str, int] = {}
    grouped: dict[tuple[str, str], dict[str, object]] = {}
    for r in rows:
        des = split_designators(r.get(info.columns.get("designator", ""), ""))
        qty_raw = r.get(info.columns.get("quantity", ""), "")
        try:
            qty = int(float(qty_raw)) if qty_raw else len(des)
        except (ValueError, TypeError):
            qty = len(des)
        blob = " ".join(str(v) for v in r.values()).lower()
        value = r.get(info.columns.get("value", ""), "").strip() if "value" in info.columns else ""
        footprint = r.get(info.columns.get("footprint", ""), "").strip() if "footprint" in info.columns else ""
        lcsc = r.get(info.columns.get("lcsc", ""), "").strip() if "lcsc" in info.columns else ""
        if _is_dnp_row(blob, des, qty):
            info.dnp_rows += 1
            continue
        info.designators.extend(des)
        for d in des:
            seen[d] = seen.get(d, 0) + 1
        info.total_qty += qty
        if des and qty != len(des):
            info.qty_mismatch.append(f"{','.join(des[:6])} 数量列={qty} 但位号 {len(des)} 个")
        for d in des:
            info.components.append({"designator": d, "value": value,
                                    "footprint": footprint, "lcsc": lcsc,
                                    "quantity": str(qty)})
        if lcsc and not is_valid_lcsc_code(lcsc):
            info.invalid_lcsc.append({"designator": ",".join(des), "value": value, "code": lcsc})
        if des and not lcsc:
            label = value or ",".join(des[:3])
            info.missing_lcsc.append(label)
            keyword = " ".join(p for p in (value, footprint) if p).strip() or label
            info.missing_lcsc_links.append({"label": label, "keyword": keyword,
                                            "url": lcsc_search_url(keyword)})
        key = (value.strip().lower(), footprint.strip().lower())
        if des and key != ("", ""):
            g = grouped.setdefault(key, {"value": value, "footprint": footprint,
                                         "designators": [], "quantity": 0,
                                         "lcsc_codes": []})
            g["designators"].extend(des)
            g["quantity"] = int(g["quantity"]) + max(qty, len(des))
            if lcsc and lcsc not in g["lcsc_codes"]:
                g["lcsc_codes"].append(lcsc)
    info.duplicates = sorted(d for d, n in seen.items() if n > 1)
    info.merge_suggestions = [{**g, "designators": list(dict.fromkeys(g["designators"]))}
                              for g in grouped.values() if len(set(g["designators"])) > 1]
    return info


def cleaned_bom_csv(source: BomInfo | list[dict[str, object]], *, encoding: str = "utf-8-sig") -> str:
    """Return a cleaned, merged BOM CSV without DNP rows."""
    if isinstance(source, BomInfo):
        records = list(source.components)
    else:
        records = list(source or [])
    groups: dict[tuple[str, str, str], dict[str, object]] = {}
    for row in records:
        blob = " ".join(str(v) for v in row.values()).lower()
        des = str(row.get("designator", row.get("Designator", ""))).strip()
        if not des or re.search(r"\bdnp\b|(?:^|[^a-z])n/?c(?:$|[^a-z])|不贴|空贴|不装|不焊", blob):
            continue
        value = str(row.get("value", row.get("Value", "")) or "").strip()
        footprint = str(row.get("footprint", row.get("Footprint", "")) or "").strip()
        lcsc = str(row.get("lcsc", row.get("LCSC Part #", "")) or "").strip()
        key = (value.lower(), footprint.lower(), lcsc.upper())
        group = groups.setdefault(key, {"designators": [], "value": value,
                                        "footprint": footprint, "lcsc": lcsc,
                                        "quantity": 0})
        designators = split_designators(des)
        group["designators"].extend(designators)
        try:
            q = int(float(str(row.get("quantity", row.get("Quantity", "")) or "")))
        except (TypeError, ValueError):
            q = len(designators)
        group["quantity"] = int(group["quantity"]) + max(q, len(designators))
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("Designator", "Quantity", "Value", "Footprint", "LCSC Part #"))
    for group in groups.values():
        des = list(dict.fromkeys(group["designators"]))
        writer.writerow((",".join(des), len(des), group["value"], group["footprint"], group["lcsc"]))
    return out.getvalue()


export_cleaned_bom_csv = cleaned_bom_csv


def parse_cpl(filename: str, data: bytes) -> CplInfo:
    rows = read_table(filename, data)
    info = CplInfo(filename=filename, rows=len(rows))
    if not rows:
        return info
    info.columns = map_columns(list(rows[0].keys()))
    header_blob = " ".join(rows[0].keys()).lower()
    if re.search(r"\b(mil|mils|inch|inches)\b|英寸|mil", header_blob):
        info.unit_suspect = True
        info.unit_hint = "表头含 mil/inch，确认下单系统要求的坐标单位"
    seen: dict[str, int] = {}
    for r in rows:
        des = split_designators(r.get(info.columns.get("designator", ""), ""))
        info.designators.extend(des)
        for d in des:
            seen[d] = seen.get(d, 0) + 1
        layer = r.get(info.columns.get("layer", ""), "").lower()
        if layer in ("t", "top", "顶层", "正面") or "top" in layer or "顶" in layer:
            info.top_count += len(des) or 1
        elif layer in ("b", "bottom", "底层", "反面") or "bot" in layer or "底" in layer:
            info.bottom_count += len(des) or 1
        rot = r.get(info.columns.get("rotation", ""), "")
        if "rotation" in info.columns and rot.strip() == "":
            info.missing_rotation += 1
        if "x" in info.columns and "y" in info.columns:
            raw_x = r.get(info.columns["x"], "").strip()
            raw_y = r.get(info.columns["y"], "").strip()
            # Accept decimal values and a trailing engineering unit.  A row
            # with an unparseable coordinate remains represented in the normal
            # row/designator checks and is handled as an out-of-range warning
            # by the orchestration layer only when numeric coordinates exist.
            try:
                x_match = re.match(r"^([-+]?\d+(?:\.\d+)?)\s*(mm|mil|inch|in)?$", raw_x, re.I)
                y_match = re.match(r"^([-+]?\d+(?:\.\d+)?)\s*(mm|mil|inch|in)?$", raw_y, re.I)
                if x_match and y_match:
                    x = float(x_match.group(1)); y = float(y_match.group(1))
                    info.coordinates.extend((d, x, y) for d in (des or ["?"]))
                    for d in (des or ["?"]):
                        info.placements.append({
                            "designator": d,
                            "x": str(x), "y": str(y),
                            "rotation": r.get(info.columns.get("rotation", ""), "").strip() if "rotation" in info.columns else "",
                            "layer": layer,
                            "footprint": r.get(info.columns.get("footprint", ""), "").strip() if "footprint" in info.columns else "",
                            "value": r.get(info.columns.get("value", ""), "").strip() if "value" in info.columns else "",
                        })
                    units = {u.lower() for u in (x_match.group(2), y_match.group(2)) if u}
                    if units and units != {"mm"}:
                        info.unit_suspect = True
                        info.unit_hint = "坐标值带 mil/inch 后缀，确认已换算为 mm"
            except (TypeError, ValueError):
                pass
    info.duplicates = sorted(d for d, n in seen.items() if n > 1)
    return info
