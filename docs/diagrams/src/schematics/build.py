"""Draw the three schematic sheets into docs/diagrams/.

Needs schemdraw and Pillow:  pip install schemdraw pillow
Run from anywhere:           python docs/diagrams/src/schematics/build.py
"""
import subprocess
import sys
from pathlib import Path

from frame import frame

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1]

SHEETS = [
    ("controller.py", "s1_raw.png", "schematic_controller.png", "Controller, inputs and communication", 0),
    ("drivers.py", "s2_raw.png", "schematic_drivers.png", "MOSFET driver stages, 12 V loads", 3000),
    ("power.py", "s3_raw.png", "schematic_power.png", "Power distribution and protection", 0),
]

for n, (script, raw, out, title, width) in enumerate(SHEETS, start=1):
    subprocess.run([sys.executable, script], cwd=HERE, check=True)
    size = frame(HERE / raw, OUT / out, title, n, len(SHEETS), width=width)
    (HERE / raw).unlink()
    print(f"{out}: {size[0]}x{size[1]}")
