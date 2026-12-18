"""jlc-preflight: local-first JLCPCB （嘉立创） pre-order checker."""
from .checker import Report, free_prototype_eligibility, run_check, write_order_package
from .assembly import (classify_footprint, component_statistics, estimate_price,
                       orientation_recommendation, orientation_recommendations,
                       orientation_csv, ORIENTATION_RULES, ORIENTATION_TABLE)
from .panel import panelize, panelize_zip, generate_panel
from .impedance import (Stackup, PRESETS, microstrip_impedance, differential_impedance,
                        calculate_impedance, calculate_differential_impedance, solve_width, recommend_width)
from .diff import diff_archives, compare_archives

__version__ = "1.1.0"
__all__ = ["Report", "run_check", "write_order_package", "free_prototype_eligibility",
           "classify_footprint", "component_statistics", "estimate_price",
           "orientation_recommendation", "orientation_recommendations", "orientation_csv", "ORIENTATION_RULES", "ORIENTATION_TABLE",
           "panelize", "panelize_zip", "generate_panel", "Stackup", "PRESETS",
           "microstrip_impedance", "differential_impedance", "calculate_impedance",
           "calculate_differential_impedance", "solve_width", "recommend_width",
           "diff_archives", "compare_archives", "__version__"]
