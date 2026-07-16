"""Isolate audio↔display contention from TFLite contention.

Opens audio (sd.InputStream at 48kHz like device.py), does NO inference,
cycles through all 6 faces every 2 seconds using the SAME mic.pause +
drain + display.show + mic.resume pattern as device.py.

If this renders cleanly:
  TFLite/inference is the real culprit, not raw audio DMA.

If this also shows white/gray flicker:
  Raw audio DMA alone is enough to corrupt SPI on this setup.
"""
import sys
import time
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly
from display import ST7789Display, STATES

NATIVE_RATE = 48000
HOP_SAMPLES_NATIVE = int(NATIVE_RATE * 1.0)


def find_voicehat() -> int:
    for i, d in enumerate(sd.query_devices()):
        n = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in n or "googlevoi" in n):
            return i
    raise RuntimeError("voicehat not found")


def audio_callback(indata, frames, time_info, status):
    # Mimic device.py's callback work — resample to 16kHz, no actual use
    mono_native = indata[:, 0].astype(np.float32) / 32768.0
    _ = resample_poly(mono_native, 1, 3).astype(np.float32)


def main():
    print("opening mic")
    idx = find_voicehat()
    stream = sd.InputStream(
        samplerate=NATIVE_RATE, channels=2, dtype="int16",
        blocksize=HOP_SAMPLES_NATIVE, device=idx, callback=audio_callback,
    )
    stream.start()
    time.sleep(0.5)
    print("mic running")

    print("opening display at 1MHz (slow but signal-integrity-robust)")
    disp = ST7789Display(Path.home() / "faces", rotation=90, spi_baudrate=1_000_000)
    print("display init done")

    print("\n>>> LOOK AT THE PI SCREEN NOW <<<")
    print(">>> 3-second countdown before face cycling begins <<<")
    for s in [3, 2, 1]:
        print(f"  {s}...")
        time.sleep(1)

    print("cycling faces with audio active (4s each, 2 cycles)...")
    for cycle in range(2):
        for state in STATES:
            try:
                stream.stop()
                time.sleep(0.2)
                t0 = time.perf_counter()
                disp.show(state)
                ms = (time.perf_counter() - t0) * 1000
                time.sleep(0.05)
                stream.start()
                print(f"  [{cycle}] {state} ({ms:.0f}ms)")
            except Exception as e:
                print(f"  [{cycle}] {state} ERROR: {e}")
            time.sleep(4)

    print("cleanup")
    stream.stop()
    stream.close()
    disp.close()


if __name__ == "__main__":
    main()
