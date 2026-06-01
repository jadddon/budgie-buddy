"""Test hardware rotation (chip MADCTL) instead of PIL rotation.

If this renders cleanly, the bug is in PIL's rotated image buffer.
"""
import time
import board, digitalio
from adafruit_rgb_display import st7789
from PIL import Image
from pathlib import Path

cs = digitalio.DigitalInOut(board.CE0)
dc = digitalio.DigitalInOut(board.D25)
rst = digitalio.DigitalInOut(board.D27)
spi = board.SPI()

# Initialize in landscape (320x240) with rotation 90 baked into chip
disp = st7789.ST7789(
    spi, cs=cs, dc=dc, rst=rst,
    width=320, height=240,
    rotation=90,
    baudrate=4_000_000,
)

# Load PNGs natively at 320x240 (no PIL rotation)
faces = {
    name: Image.open(Path.home() / "faces" / f"{name}.png").convert("RGB")
    for name in ["angry", "beak-grind", "chatter", "quiet"]
}

print("first call (warmup, may render partial)")
disp.image(faces["angry"])
time.sleep(2)

for state in ["beak-grind", "chatter", "quiet", "angry"]:
    print(f"showing {state}")
    t0 = time.perf_counter()
    disp.image(faces[state])
    print(f"  ({(time.perf_counter()-t0)*1000:.0f} ms)")
    time.sleep(2)

print("done")
