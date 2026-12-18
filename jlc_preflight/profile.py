"""Editable local manufacturing rule profiles.

Values are public reference capabilities only. Final limits are set by the
selected board house's current order page and engineering review.
"""
from __future__ import annotations
import json, os

DEFAULT_PROFILES = {
    "jlc": {"name":"嘉立创", "trace_mm":0.10, "spacing_mm":0.10, "min_hole_mm":0.15, "annular_mm":0.05, "edge_mm":0.20, "silk_mm":0.15},
    "hq": {"name":"华秋", "trace_mm":0.10, "spacing_mm":0.10, "min_hole_mm":0.20, "annular_mm":0.05, "edge_mm":0.20, "silk_mm":0.15},
    "pcbway": {"name":"PCBWay", "trace_mm":0.10, "spacing_mm":0.10, "min_hole_mm":0.20, "annular_mm":0.05, "edge_mm":0.25, "silk_mm":0.15},
}

def load_profile(value=None):
    """Resolve built-in id or a JSON profile file to a validated dict."""
    if value is None:
        return dict(DEFAULT_PROFILES["jlc"])
    if isinstance(value, dict):
        raw = dict(value)
    else:
        key = str(value).strip().lower()
        if key in DEFAULT_PROFILES:
            return dict(DEFAULT_PROFILES[key])
        with open(os.fspath(value), encoding="utf-8") as fh:
            raw = json.load(fh)
    base = dict(DEFAULT_PROFILES["jlc"])
    base.update(raw)
    # Accept concise names used by JSON/UI integrations while exporting one
    # stable ``*_mm`` vocabulary.
    aliases = {"trace": "trace_mm", "line_width": "trace_mm", "linewidth": "trace_mm",
               "spacing": "spacing_mm", "line_spacing": "spacing_mm",
               "min_hole": "min_hole_mm", "min_drill": "min_hole_mm",
               "annular": "annular_mm", "ring": "annular_mm",
               "edge": "edge_mm", "edge_clearance": "edge_mm",
               "silk": "silk_mm", "silkscreen": "silk_mm"}
    for old, new in aliases.items():
        if old in raw and new not in raw:
            base[new] = raw[old]
    for k in ("trace_mm","spacing_mm","min_hole_mm","annular_mm","edge_mm","silk_mm"):
        try: base[k] = float(base[k])
        except (TypeError, ValueError): raise ValueError(f"规则值无效：{k}")
        if base[k] <= 0: raise ValueError(f"规则值必须大于 0：{k}")
    base["name"] = str(base.get("name") or "自定义")
    return base
