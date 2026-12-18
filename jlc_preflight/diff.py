"""Local Gerber/BOM/CPL revision comparison.

The comparison is metadata-oriented and intentionally leaves pixel/shape
comparison to a dedicated EDA viewer. Both archives remain on the local disk.
"""
from __future__ import annotations
import os
from collections import Counter
from typing import Any

from .checker import collect_files
from . import gerber as G
from .drill import parse_drill
from .bomcpl import detect_table_kind, parse_bom, parse_cpl


def _parts(path: str | bytes) -> list[tuple[str, bytes]]:
    if isinstance(path, (bytes, bytearray)):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".zip") as f:
            f.write(path); f.flush(); return collect_files(f.name)
    return collect_files(str(path))


def _classify(files: list[tuple[str, bytes]]) -> dict[str, Any]:
    gs, drills, bom, cpl = [], [], [], []
    for n, data in files:
        low = os.path.basename(n).lower()
        head = data[:8000].decode("latin-1", "ignore")
        try:
            table_kind = detect_table_kind(low, data)
            if table_kind == "bom":
                bom.append((n, data)); continue
            if table_kind == "cpl":
                cpl.append((n, data)); continue
            if G.looks_like_drill(head) or G.identify_layer(low, head) == G.DRILL:
                drills.append(parse_drill(n, data.decode("latin-1", "ignore"))); continue
            if G.looks_like_gerber(head) or os.path.splitext(low)[1] in G.GERBER_EXTS:
                gs.append(G.parse_gerber(n, data.decode("latin-1", "ignore")))
        except Exception:
            continue
    by_kind: dict[str, list[Any]] = {}
    for g in gs: by_kind.setdefault(g.layer, []).append(g)
    ref = next((g for g in gs if g.layer == G.OUTLINE and g.bbox), None) or next((g for g in gs if g.layer == G.TOP_CU and g.bbox), None)
    size = [round(ref.width_mm, 2), round(ref.height_mm, 2)] if ref else None
    layers = 0
    if G.TOP_CU in by_kind: layers += 1
    if G.BOT_CU in by_kind: layers += 1
    layers += len(by_kind.get(G.INNER_CU, []))
    hole_count = sum(d.hole_count for d in drills)
    hole_diameters = Counter()
    for d in drills:
        for dia, count in d.used_tools.items():
            # used_tools keys are tool IDs, tools maps IDs to diameter
            if dia in d.tools: hole_diameters[round(d.tools[dia], 4)] += count
    # Some parsers expose holes directly, which is more reliable than tool use.
    if not hole_diameters:
        for d in drills:
            for h in getattr(d, "holes", []):
                try: hole_diameters[round(float(h[2]), 4)] += 1
                except Exception: pass
    bom_info = parse_bom(*bom[0]) if bom else None
    cpl_info = parse_cpl(*cpl[0]) if cpl else None
    bom_rows = {}
    if bom_info:
        for comp in bom_info.components:
            bom_rows[str(comp.get("designator", "")).strip()] = {
                "value": comp.get("value", ""), "footprint": comp.get("footprint", ""),
                "lcsc": comp.get("lcsc", ""), "quantity": comp.get("quantity", "")}
    cpl_rows = {}
    if cpl_info:
        for p in cpl_info.placements:
            d = str(p.get("designator", "")).strip()
            cpl_rows[d] = {k: p.get(k, "") for k in ("x", "y", "layer", "rotation", "footprint")}
    return {"files": sorted(n for n, _ in files), "layers": layers, "size": size,
            "hole_count": hole_count, "hole_diameters": dict(sorted(hole_diameters.items())),
            "bom": bom_rows, "cpl": cpl_rows}


def _mapping_diff(old: dict, new: dict) -> dict:
    old_keys, new_keys = set(old), set(new)
    added, removed = sorted(new_keys-old_keys), sorted(old_keys-new_keys)
    changed = []
    for key in sorted(old_keys & new_keys):
        if old[key] != new[key]:
            item = {"designator": key, "old": old[key], "new": new[key]}
            # Values are promoted for convenient CLI/web rendering.
            if old[key].get("value") != new[key].get("value"):
                item["old_value"] = old[key].get("value", ""); item["new_value"] = new[key].get("value", "")
            changed.append(item)
    return {"added": added, "removed": removed, "changed": changed,
            "added_designators": added, "removed_designators": removed,
            "value_changes": [x for x in changed if "old_value" in x],
            "count_old": len(old), "count_new": len(new),
            "changed_any": bool(added or removed or changed)}


def diff_archives(old_path: str, new_path: str) -> dict:
    """Compare two local Gerber order archives and return JSON-safe metadata."""
    old, new = _classify(_parts(old_path)), _classify(_parts(new_path))
    size_changed = old["size"] != new["size"]
    layers_changed = old["layers"] != new["layers"]
    hole_count_changed = old["hole_count"] != new["hole_count"]
    diameters_changed = old["hole_diameters"] != new["hole_diameters"]
    drill_changed = hole_count_changed or diameters_changed
    out = {
      "old": {"source": os.path.basename(str(old_path)), "layers": old["layers"], "board_size_mm": old["size"], "drill": {"holes": old["hole_count"], "diameters": old["hole_diameters"]}},
      "new": {"source": os.path.basename(str(new_path)), "layers": new["layers"], "board_size_mm": new["size"], "drill": {"holes": new["hole_count"], "diameters": new["hole_diameters"]}},
      "layers": {"old": old["layers"], "new": new["layers"], "changed": layers_changed},
      "board_size": {"old": old["size"], "new": new["size"], "changed": size_changed},
      "board_size_mm": {"old": old["size"], "new": new["size"], "changed": size_changed},
      "drill": {"old_holes": old["hole_count"], "new_holes": new["hole_count"],
                "old_diameters": old["hole_diameters"], "new_diameters": new["hole_diameters"],
                "count_changed": hole_count_changed,
                "diameters_changed": diameters_changed,
                "changed": drill_changed},
      "bom": _mapping_diff(old["bom"], new["bom"]),
      "cpl": _mapping_diff(old["cpl"], new["cpl"]),
    }
    out["changed"] = bool(size_changed or layers_changed or drill_changed or out["bom"]["changed_any"] or out["cpl"]["changed_any"])
    # Run the normal local checker as a best-effort score comparison. This
    # never blocks metadata diff when one archive is intentionally partial.
    try:
        from .checker import run_check
        old_score, new_score = run_check(old_path).score, run_check(new_path).score
        out["score"] = {"old": old_score, "new": new_score, "delta": new_score - old_score}
        out["score_change"] = new_score - old_score
    except Exception:
        out["score"] = {"old": None, "new": None, "delta": None}
        out["score_change"] = None
    return out

compare_archives = diff_archives
compare = diff_archives


def render_diff_text(result: dict) -> str:
    lines = ["Gerber 版本对比（本地）"]
    lines.append(f"层数：{result['layers']['old']} → {result['layers']['new']}" + ("（变化）" if result['layers']['changed'] else ""))
    lines.append(f"板尺寸：{result['board_size']['old']} → {result['board_size']['new']}" + ("（变化）" if result['board_size']['changed'] else ""))
    d = result["drill"]
    lines.append(f"钻孔数量：{d['old_holes']} → {d['new_holes']} 个" +
                 ("（变化）" if d.get("count_changed") else ""))
    lines.append(f"孔径分布：{d.get('old_diameters', {})} → {d.get('new_diameters', {})}" +
                 ("（变化）" if d.get("diameters_changed") else ""))
    for label in ("bom", "cpl"):
        x = result[label]
        lines.append(f"{label.upper()}：新增 {len(x['added'])}，删除 {len(x['removed'])}，变化 {len(x['changed'])}")
        if x.get("value_changes"):
            lines.extend(f"  {v['designator']} 值 {v['old_value']} → {v['new_value']}" for v in x["value_changes"])
    if result.get("score") and result["score"].get("old") is not None:
        sc = result["score"]; lines.append(f"评分：{sc['old']} → {sc['new']}（{sc['delta']:+d}）")
    lines.append("结论：" + ("检测到变化" if result["changed"] else "未检测到元数据变化"))
    return "\n".join(lines)
# Backwards-compatible descriptive aliases for integrations.
diff_zip = diff_archives
diff_versions = diff_archives
