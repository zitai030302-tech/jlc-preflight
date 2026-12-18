"""jlc-preflight: local-first JLCPCB （嘉立创） pre-order checker."""
from .checker import Report, free_prototype_eligibility, run_check, write_order_package
from .assembly import (classify_footprint, component_statistics, dfa_checks, analyze_dfa, run_dfa_checks, estimate_price, quote_facts, quote_facts_summary, PACKAGE_SIZE_TABLE,
                       orientation_recommendation, orientation_recommendations,
                       orientation_csv, ORIENTATION_RULES, ORIENTATION_TABLE)
from .panel import panelize, panelize_zip, generate_panel
from .impedance import (Stackup, PRESETS, microstrip_impedance, differential_impedance,
                        calculate_impedance, calculate_differential_impedance, solve_width, recommend_width)
from .diff import diff_archives, compare_archives
from .drill import (aggregate_drill_chart, drill_chart, measure_points,
                    measure_distance, mirror_point, bottom_mirror_transform)
from .profile import DEFAULT_PROFILES, load_profile
from .bomcpl import (is_valid_lcsc_code, validate_lcsc_code, parse_lcsc_code, cleaned_bom_csv, export_cleaned_bom_csv)
from .stencil import stencil_info_card, suggested_frame_size, stencil_info_from_report
from .kicad import parse_kicad_pcb, load_kicad, parse_kicad_file, parse_kicad, to_gerber_infos, export_kicad_dru, export_altium_summary

__version__ = "1.4.0"
__all__ = ["Report", "run_check", "write_order_package", "free_prototype_eligibility",
           "classify_footprint", "component_statistics", "dfa_checks", "analyze_dfa", "run_dfa_checks", "PACKAGE_SIZE_TABLE", "estimate_price", "quote_facts", "quote_facts_summary",
           "orientation_recommendation", "orientation_recommendations", "orientation_csv", "ORIENTATION_RULES", "ORIENTATION_TABLE",
           "panelize", "panelize_zip", "generate_panel", "Stackup", "PRESETS",
           "microstrip_impedance", "differential_impedance", "calculate_impedance",
           "calculate_differential_impedance", "solve_width", "recommend_width",
           "diff_archives", "compare_archives", "aggregate_drill_chart",
           "drill_chart", "measure_points", "measure_distance", "mirror_point",
           "bottom_mirror_transform", "DEFAULT_PROFILES", "load_profile",
           "is_valid_lcsc_code", "validate_lcsc_code", "parse_lcsc_code",
           "cleaned_bom_csv", "export_cleaned_bom_csv", "stencil_info_card",
           "suggested_frame_size", "stencil_info_from_report",
           "parse_kicad_pcb", "load_kicad", "parse_kicad_file", "parse_kicad", "to_gerber_infos", "export_kicad_dru",
           "export_altium_summary", "__version__"]
