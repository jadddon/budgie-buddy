"""Test the exact show() pattern: black-clear + sleep + face image, with mic.

This isolates whether the back-to-back image() calls are the problem.
Cycles between two faces using the show() method, which does the clear-
sleep-face dance each time. Times each component.
"""
from __future__ import annotations

import statistics
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly

from inference import WINDOW_SAMPLES
from display import ST7789Display


def find_voicehat() -> int:
    for i, d in enumerate(sd.query_devices()):
        n = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in n or "googlevoi" in n):
            return i
    raise RuntimeError("voicehat not found")


def main() -> None:
    print("init mic")
    idx = find_voicehat()
    buffer = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
    lock = threading.Lock()

    def cb(indata, frames, time_info, status):
        nonlocal buffer
        mono = indata[:, 0].astype(np.float32) / 32768.0
        m16 = resample_poly(mono, 1, 3).astype(np.float32)
        with lock:
            n = len(m16)
            if n >= WINDOW_SAMPLES:
                buffer = m16[-WINDOW_SAMPLES:].copy()
            else:
                buffer = np.concatenate([buffer[n:], m16])

    stream = sd.InputStream(
        samplerate=48000, channels=2, dtype="int16",
        blocksize=48000, device=idx, callback=cb,
    )

    print("init display")
    disp = ST7789Display(Path.home() / "faces", rotation=90)

    print("\nstart mic + 10 cycles of show() between angry and beak-grind")
    stream.start()
    time.sleep(0.5)

    show_times = []
    for i in range(10):
        state = "angry" if i % 2 == 0 else "beak-grind"
        t0 = time.perf_counter()
        disp.show(state)
        dt = (time.perf_counter() - t0) * 1000
        show_times.append(dt)
        print(f"  [{i:02d}] show({state:<11})  {dt:7.1f} ms")
        time.sleep(1.0)  # match device.py's hop

    stream.stop()
    stream.close()

    print(f"\nshow() stats: min={min(show_times):.1f} med={statistics.median(show_times):.1f} "
          f"max={max(show_times):.1f} stdev={statistics.stdev(show_times):.1f} ms")
    print(f"\nExpected: ~700ms each (350 clear + 50 sleep + 350 image)")
    print("Visually: did the screen alternate angry and beak-grind faces?")


if __name__ == "__main__":
    main()
