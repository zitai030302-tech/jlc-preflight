"""jlc-preflight: local-first JLCPCB （嘉立创） pre-order checker."""
from .checker import Report, free_prototype_eligibility, run_check

__version__ = "0.4.0"
__all__ = ["Report", "run_check", "free_prototype_eligibility", "__version__"]
