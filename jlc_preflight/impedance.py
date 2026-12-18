"""Approximate controlled-impedance calculator for common JLC stackups.

Values are engineering references only.  Verify the final stackup and trace
geometry with JLCPCB's impedance calculator and the order page.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import math

@dataclass(frozen=True)
class Stackup:
    name: str
    layers: int
    dielectric_height_mm: float
    er: float = 4.3
    copper_thickness_mm: float = 0.035
    note: str = "参考值，以嘉立创阻抗计算器/下单页为准"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["h_mm"] = d["dielectric_height_mm"]
        d["t_mm"] = d["copper_thickness_mm"]
        return d

# Public aliases make this easy to consume from CLI/web clients.
PRESETS: dict[str, Stackup] = {
    # On a two-layer board the reference plane is the opposite copper layer,
    # so the effective dielectric height is close to the finished board
    # thickness.  It is a board-level estimate and excludes solder mask.
    "2layer_1.6mm": Stackup("2 层 1.6mm FR4（外层参考）", 2, 1.50, 4.3, 0.035),
    "2l_1.6": Stackup("2 层 1.6mm FR4（外层参考）", 2, 1.50, 4.3, 0.035),
    "4layer_1.6mm": Stackup("4 层 1.6mm JLC04161H 类（L1-L2）", 4, 0.11, 4.2, 0.035),
    "4l_1.6": Stackup("4 层 1.6mm JLC04161H 类（L1-L2）", 4, 0.11, 4.2, 0.035),
    "4layer_1.2mm": Stackup("4 层 1.2mm FR4（外层参考）", 4, 0.12, 4.3, 0.035),
    "4l_1.2": Stackup("4 层 1.2mm FR4（外层参考）", 4, 0.12, 4.3, 0.035),
}
STACKUPS = PRESETS


def _resolve(stackup: Stackup | str | dict | None, **kwargs) -> Stackup:
    if isinstance(stackup, Stackup):
        return stackup
    if isinstance(stackup, str):
        if stackup in PRESETS:
            return PRESETS[stackup]
        # tolerate display-name lookup
        for p in PRESETS.values():
            if p.name == stackup:
                return p
        raise KeyError(f"unknown stackup: {stackup}")
    if isinstance(stackup, dict):
        return Stackup(
            str(stackup.get("name", "custom")), int(stackup.get("layers", 2)),
            float(stackup.get("dielectric_height_mm", stackup.get("h_mm", 0.2))),
            float(stackup.get("er", 4.3)),
            float(stackup.get("copper_thickness_mm", stackup.get("t_mm", 0.035))),
        )
    return Stackup("custom", int(kwargs.get("layers", 2)), float(kwargs.get("h_mm", kwargs.get("dielectric_height_mm", 0.2))),
                   float(kwargs.get("er", 4.3)), float(kwargs.get("t_mm", kwargs.get("copper_thickness_mm", 0.035))))


def microstrip_impedance(width_mm: float, dielectric_height_mm: float, er: float = 4.3,
                         copper_thickness_mm: float = 0.035) -> float:
    """Return approximate single-ended microstrip Z0 in ohms.

    This is the IPC-2141 style closed-form expression and includes a small
    effective width correction for copper thickness.  It is intentionally
    conservative and only useful for preliminary routing decisions.
    """
    w, h, t, er = map(float, (width_mm, dielectric_height_mm, copper_thickness_mm, er))
    if w <= 0 or h <= 0 or er <= 0:
        raise ValueError("width, dielectric height and er must be positive")
    # IPC-2141 approximation, with t folded into the effective width.
    we = w + t / math.pi
    z = 87.0 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * we + 1e-12))
    # The closed form becomes nonphysical for very wide traces. Clamp to a
    # useful positive range so a solver can safely bracket it.
    return max(1e-3, float(z))


def differential_impedance(width_mm: float, spacing_mm: float, dielectric_height_mm: float,
                           er: float = 4.3, copper_thickness_mm: float = 0.035) -> float:
    """Return approximate edge-coupled differential microstrip impedance."""
    if spacing_mm < 0:
        raise ValueError("spacing must be non-negative")
    z0 = microstrip_impedance(width_mm, dielectric_height_mm, er, copper_thickness_mm)
    s_h = float(spacing_mm) / float(dielectric_height_mm)
    # IPC-style exponential coupling approximation.  At large spacing it tends
    # to 2*Z0 and at tight spacing it decreases smoothly.
    coupling = 0.48 * math.exp(-0.96 * s_h)
    return max(1e-3, 2.0 * z0 * (1.0 - coupling))

# Common integration entry points. ``calculate_impedance`` accepts either a
# custom geometry (dielectric_height_mm/er/copper_thickness_mm) or a named
# reference stackup.
def calculate_impedance(width_mm: float, spacing_mm: float = 0.2,
                        dielectric_height_mm: float | None = None, er: float | None = None,
                        copper_thickness_mm: float | None = None,
                        differential: bool = False, stackup: Stackup | str | dict | None = None) -> float:
    if stackup is not None:
        p = _resolve(stackup)
        dielectric_height_mm = p.dielectric_height_mm if dielectric_height_mm is None else dielectric_height_mm
        er = p.er if er is None else er
        copper_thickness_mm = p.copper_thickness_mm if copper_thickness_mm is None else copper_thickness_mm
    h = 0.2 if dielectric_height_mm is None else float(dielectric_height_mm)
    e = 4.3 if er is None else float(er)
    t = 0.035 if copper_thickness_mm is None else float(copper_thickness_mm)
    return (differential_impedance(width_mm, spacing_mm, h, e, t) if differential
            else microstrip_impedance(width_mm, h, e, t))

calculate_differential_impedance = differential_impedance


def solve_width(target_ohms: float, dielectric_height_mm: float, er: float = 4.3,
                copper_thickness_mm: float = 0.035, spacing_mm: float | None = None,
                differential: bool = False, tolerance: float = 0.01) -> float:
    """Numerically solve trace width for a target impedance in millimetres."""
    target = float(target_ohms)
    if target <= 0:
        raise ValueError("target impedance must be positive")
    fn = (lambda w: differential_impedance(w, spacing_mm or 0.0, dielectric_height_mm, er, copper_thickness_mm)) if differential else \
         (lambda w: microstrip_impedance(w, dielectric_height_mm, er, copper_thickness_mm))
    lo = max(0.001, float(dielectric_height_mm) * 1e-4)
    hi = max(float(dielectric_height_mm) * 20.0, 1.0)
    # impedance decreases with width. Expand low end if required.
    for _ in range(20):
        if fn(lo) >= target:
            break
        lo *= 0.5
    for _ in range(20):
        if fn(hi) <= target:
            break
        hi *= 2.0
    # Bisection on monotonic range.
    for _ in range(100):
        mid = (lo + hi) / 2.0
        if fn(mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo <= tolerance / 1000:
            break
    return round((lo + hi) / 2.0, 4)


def recommend_width(target_ohms: float = 50.0, stackup: Stackup | str | dict = "4layer_1.6mm",
                     differential: bool = False, spacing_mm: float = 0.2) -> dict:
    p = _resolve(stackup)
    width = solve_width(target_ohms, p.dielectric_height_mm, p.er, p.copper_thickness_mm,
                        spacing_mm, differential)
    z = (differential_impedance(width, spacing_mm, p.dielectric_height_mm, p.er, p.copper_thickness_mm)
         if differential else microstrip_impedance(width, p.dielectric_height_mm, p.er, p.copper_thickness_mm))
    return {"target_ohms": float(target_ohms), "width_mm": width, "spacing_mm": float(spacing_mm),
            "impedance_ohms": round(z, 2), "differential": bool(differential),
            "stackup": p.to_dict(), "note": p.note}


def calculate(width_mm: float, spacing_mm: float = 0.2, stackup: Stackup | str | dict = "4layer_1.6mm",
              differential: bool = False) -> dict:
    p = _resolve(stackup)
    z = (differential_impedance(width_mm, spacing_mm, p.dielectric_height_mm, p.er, p.copper_thickness_mm)
         if differential else microstrip_impedance(width_mm, p.dielectric_height_mm, p.er, p.copper_thickness_mm))
    return {"width_mm": float(width_mm), "spacing_mm": float(spacing_mm), "impedance_ohms": round(z, 2),
            "differential": bool(differential), "stackup": p.to_dict(), "note": p.note}


def impedance_report(width_mm: float, spacing_mm: float = 0.2, stackup: Stackup | str | dict = "4layer_1.6mm",
                     target_ohms: float | None = None, differential: bool = False) -> dict:
    p = _resolve(stackup)
    result = calculate(width_mm, spacing_mm, p, differential)
    if target_ohms is not None:
        result["recommendation"] = recommend_width(target_ohms, p, differential, spacing_mm)
    return result
