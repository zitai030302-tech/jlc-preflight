"""Static guards for the browser DFM helper scope.

The browser implementation has a second copy of the DRC helpers in
``web/drc.js``.  Keep both copies ordered so a helper cannot be used by an
earlier function before its lexical declaration is initialized.
"""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


def _script_source(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    if path.suffix.lower() != ".html":
        return source
    scripts = re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>", source, re.S | re.I)
    candidates = [script for script in scripts if "runGeometryDrcBase" in script]
    if not candidates:
        raise AssertionError(f"no DFM application script found in {path}")
    return max(candidates, key=len)


class WebDrcScopeTest(unittest.TestCase):
    def test_shared_dfm_helpers_are_declared_before_dfm_functions(self):
        for relative in (Path("docs/index.html"), Path("web/drc.js")):
            source = _script_source(ROOT / relative)
            dfm_markers = ("function runGeometryDrcBase", "function runDrc")
            marker_positions = [source.find(marker) for marker in dfm_markers]
            marker_positions = [position for position in marker_positions if position >= 0]
            self.assertTrue(marker_positions, f"{relative} has no DFM implementation")
            first_dfm = min(marker_positions)

            # These declarations must be in the shared factory/script scope,
            # before either DFM implementation starts.  This also catches a
            # declaration stranded inside runGeometryDrcBase or runGeometryDrc.
            cap_decl = re.search(
                r"\bconst\s+(?:(?!;).)*?\bGEOMETRY_CAP\s*=",
                source,
                re.S,
            )
            grid_decl = re.search(r"\bconst\s+pointGrid\s*=", source)
            self.assertIsNotNone(cap_decl, f"{relative} lacks GEOMETRY_CAP declaration")
            self.assertIsNotNone(grid_decl, f"{relative} lacks pointGrid declaration")
            self.assertLess(cap_decl.start(), first_dfm, f"{relative} GEOMETRY_CAP is scoped too late")
            self.assertLess(grid_decl.start(), first_dfm, f"{relative} pointGrid is scoped too late")

            self.assertNotRegex(
                source[: cap_decl.start()],
                r"\bGEOMETRY_CAP\b",
                f"{relative} uses GEOMETRY_CAP before its declaration",
            )

            # The first call site must occur after the declaration.  Search
            # before the declaration to catch TDZ use in an earlier function.
            self.assertNotRegex(
                source[: grid_decl.start()],
                r"\bpointGrid\s*\(",
                f"{relative} calls pointGrid before its declaration",
            )


if __name__ == "__main__":
    unittest.main()
