"""Reproduce device.py's exact load: mic + inference + display in parallel.

Times each display.image() call while YAMNet inference and audio capture
are running concurrently. If display writes are corrupted by CPU pressure
or thread preemption, this should show up as either elevated stdev or
full-duration writes that nonetheless render incorrect.
"""
from __future__ import annotations

import statistics
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
from PIL import Image
from scipy.signal import resample_poly

from inference import Pipeline, WINDOW_SAMPLES, HOP_S
from display import ST7789Display


def find_voicehat() -> int:
    for i, d in enumerate(sd.query_devices()):
        n = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in n or "googlevoi" in n):
            return i
    raise RuntimeError("voicehat not found")


def main() -> None:
    print("init pipeline")
    pipeline = Pipeline(
        Path.home() / "yamnet.tflite",
        Path.home() / "classifier.npz",
    )
    pipeline.warmup()
    print(f"  classes={pipeline.classes}")

    print("init mic")
    idx = find_voicehat()
    buffer = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
    lock = threading.Lock()

    def audio_cb(indata, frames, time_info, status):
        if status:
            print(f"  status: {status}")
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
        blocksize=48000, device=idx,
        callback=audio_cb,
    )

    print("init display")
    disp = ST7789Display(Path.home() / "faces", rotation=90)

    img_red = Image.new("RGB", (240, 320), (255, 0, 0))
    img_green = Image.new("RGB", (240, 320), (0, 255, 0))

    print("\nstart mic + run 10 cycles of (inference + display write)")
    stream.start()
    time.sleep(0.5)

    write_times = []
    infer_times = []

    for i in range(10):
        with lock:
            window = buffer.copy()

        t0 = time.perf_counter()
        try:
            _, _ = pipeline.predict(window)
        except Exception as e:
            print(f"  [{i}] inference error: {e}")
            continue
        infer_ms = (time.perf_counter() - t0) * 1000
        infer_times.append(infer_ms)

        img = img_red if i % 2 == 0 else img_green
        t0 = time.perf_counter()
        disp._disp.image(img)
        write_ms = (time.perf_counter() - t0) * 1000
        write_times.append(write_ms)

        print(f"  [{i:02d}]  infer={infer_ms:6.1f}ms  write={write_ms:6.1f}ms  "
              f"({'red' if i % 2 == 0 else 'green'})")
        time.sleep(0.1)  # tiny breather between cycles

    stream.stop()
    stream.close()

    print("\n==== Stats ====")
    print(f"inference: min={min(infer_times):.1f} med={statistics.median(infer_times):.1f} "
          f"max={max(infer_times):.1f} stdev={statistics.stdev(infer_times):.1f} ms")
    print(f"display write: min={min(write_times):.1f} med={statistics.median(write_times):.1f} "
          f"max={max(write_times):.1f} stdev={statistics.stdev(write_times):.1f} ms")

    print("\nVisually: did the screen alternate red and green during the test?")


if __name__ == "__main__":
    main()
