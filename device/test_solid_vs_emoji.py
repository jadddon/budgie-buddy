"""With audio running, alternate between SOLID COLORS and EMOJI FACES.

Order: solid red, solid blue, solid yellow, emoji-quiet, emoji-angry, emoji-alert.
Each held 4 seconds.

If solid colors render perfectly but emoji faces show gray/light artifacts,
the bug is byte-pattern-complexity in the pixel data — we can fix it by
using simpler graphics.

If even solid colors show artifacts, the audio simply breaks SPI display
writes regardless of data content.
"""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly
from PIL import Image
from display import ST7789Display

NATIVE_RATE = 48000
HOP_SAMPLES_NATIVE = int(NATIVE_RATE * 1.0)


def find_voicehat() -> int:
    for i, d in enumerate(sd.query_devices()):
        n = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in n or "googlevoi" in n):
            return i
    raise RuntimeError("voicehat not found")


def cb(indata, frames, time_info, status):
    mono = indata[:, 0].astype(np.float32) / 32768.0
    _ = resample_poly(mono, 1, 3).astype(np.float32)


def main():
    print("opening mic"); idx = find_voicehat()
    stream = sd.InputStream(
        samplerate=NATIVE_RATE, channels=2, dtype="int16",
        blocksize=HOP_SAMPLES_NATIVE, device=idx, callback=cb,
    )
    stream.start()
    time.sleep(0.5)
    print("mic running")

    print("opening display at 8MHz")
    disp = ST7789Display(Path.home() / "faces", rotation=90, spi_baudrate=8_000_000)

    # Pre-encode solid colors using the SAME path as face encoding
    solids = {}
    for name, rgb in [("RED", (255,0,0)), ("BLUE", (0,0,255)), ("YELLOW", (255,255,0))]:
        solids[name] = disp._encode_face(Image.new("RGB", (disp.width, disp.height), rgb))

    print("\n>>> LOOK AT PI SCREEN <<<")
    print(">>> 3s countdown <<<")
    for s in [3,2,1]: print(f"  {s}..."); time.sleep(1)

    print("\n--- SOLID COLORS (should be uniform, no detail) ---")
    for name, encoded in solids.items():
        stream.stop(); time.sleep(0.2)
        t0 = time.perf_counter()
        disp._set_window(0, 0, disp.width-1, disp.height-1)
        disp._data(encoded)
        time.sleep(0.05); stream.start()
        print(f"  solid {name} ({(time.perf_counter()-t0)*1000:.0f}ms) — should be fully {name}")
        time.sleep(4)

    print("\n--- EMOJI FACES (complex byte patterns) ---")
    for state in ["quiet", "angry", "alert"]:
        stream.stop(); time.sleep(0.2)
        t0 = time.perf_counter()
        disp.show(state)
        time.sleep(0.05); stream.start()
        print(f"  emoji {state} ({(time.perf_counter()-t0)*1000:.0f}ms) — should be {state} face")
        time.sleep(4)

    print("\ncleanup")
    stream.stop(); stream.close(); disp.close()


if __name__ == "__main__":
    main()
