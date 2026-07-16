"""Simplest possible test: solid RED, GREEN, BLUE, BLACK, WHITE on the panel.

No PNGs, no faces, no audio. If even solid colors come out as torn lines,
the driver is broken — likely SPI byte alignment or RGB565 conversion.
"""
import time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent))
from display import ST7789Display
from PIL import Image

print("opening display (rotation=90, 4MHz)")
disp = ST7789Display(Path.home() / "faces", rotation=90)

# Manually build solid-color images and push them through the same code path.
COLORS = [
    ("RED",   (255,   0,   0)),
    ("GREEN", (  0, 255,   0)),
    ("BLUE",  (  0,   0, 255)),
    ("WHITE", (255, 255, 255)),
    ("BLACK", (  0,   0,   0)),
    ("YELLOW",(255, 255,   0)),
]
for name, rgb in COLORS:
    img = Image.new("RGB", (disp.width, disp.height), rgb)
    encoded = disp._encode_face(img)
    print(f"  {name}: {len(encoded)} bytes")
    t0 = time.perf_counter()
    disp._set_window(0, 0, disp.width - 1, disp.height - 1)
    disp._data(encoded)
    print(f"    {(time.perf_counter()-t0)*1000:.0f} ms")
    time.sleep(2)
print("done")
disp.close()
