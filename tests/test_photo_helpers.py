"""Small Node smoke tests for the browser photo/p poster helper functions.

The web app is intentionally a single offline HTML file.  Extracting its script
for these two pure functions keeps the checks independent from a browser while
still exercising the exact implementation shipped to users.
"""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "docs" / "index.html"


class TestPhotoHelpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            subprocess.run(["node", "--version"], check=True,
                           capture_output=True, text=True)
        except (FileNotFoundError, subprocess.CalledProcessError):
            raise unittest.SkipTest("Node.js is unavailable")
        match = re.search(r"<script>(.*?)</script>", HTML.read_text(), re.S)
        if not match:
            raise AssertionError("docs/index.html has no inline application script")
        cls.tmp = tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                               encoding="utf-8")
        cls.tmp.write(match.group(1))
        cls.tmp.close()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "tmp"):
            Path(cls.tmp.name).unlink(missing_ok=True)

    def run_node(self, expression):
        script = (
            f"const app=require({self.tmp.name!r});\n"
            f"const result=({expression});\n"
            "process.stdout.write(JSON.stringify(result));\n"
        )
        p = subprocess.run(["node", "-e", script], check=True,
                           capture_output=True, text=True)
        return p.stdout

    def test_photo_file_types(self):
        self.assertEqual(self.run_node(
            "[app.isPhotoFile('board.jpg'), app.isPhotoFile('board.PNG'), "
            "app.isPhotoFile('board.webp'), app.isPhotoFile('board.gif'), "
            "app.isPhotoFile('x.bin','image/jpeg'), app.isPhotoFile('x.bin','image/gif')]"),
            "[true,true,true,false,true,false]")

    def test_poster_source_prefers_user_photo(self):
        self.assertEqual(self.run_node(
            "[app.posterImageSource(true), app.posterImageSource(false)]"),
            '["photo","clean"]')
