"""Generate the tiny hand-written KiCad fixture used by parser checks."""
from pathlib import Path
from shutil import copyfile

HERE = Path(__file__).resolve().parents[1]
src = HERE / "tests" / "sample_minimal.kicad_pcb"
out = Path(__file__).with_name("sample_minimal.kicad_pcb")
copyfile(src, out)
print(out)
