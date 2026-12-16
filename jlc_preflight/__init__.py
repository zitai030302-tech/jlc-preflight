"""jlc-preflight: local-first JLCPCB （嘉立创） pre-order checker."""
from .checker import Report, run_check

__version__ = "0.2.0"
__all__ = ["Report", "run_check", "__version__"]
