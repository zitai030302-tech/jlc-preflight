"""jlc-preflight: local-first JLCPCB （嘉立创） pre-order checker."""
from .checker import Report, free_prototype_eligibility, run_check, write_order_package

__version__ = "0.5.0"
__all__ = ["Report", "run_check", "write_order_package", "free_prototype_eligibility", "__version__"]
