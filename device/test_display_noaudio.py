"""Cycle through all 6 faces with NO audio stream running.

If this renders cleanly but the full device.py shows torn frames,
the bug is I2S audio DMA contending with SPI on the Pi Zero 2 W.
"""
import time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent))
from display import ST7789Display, STATES

print("opening display (rotation=90)")
disp = ST7789Display(Path.home() / "faces", rotation=90)
print("display ready — cycling all 6 faces, 2s each, no audio")
for state in STATES:
    print(f"  show {state}")
    t0 = time.perf_counter()
    disp.show(state)
    print(f"    {(time.perf_counter()-t0)*1000:.0f} ms")
    time.sleep(2)
print("done")
disp.close()
