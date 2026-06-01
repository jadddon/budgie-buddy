"""Verify luma.lcd ST7789 driver works under audio load.

Cycles through all 6 faces with mic active. If this renders cleanly,
luma.lcd is the answer. Direct comparison to diagnose_show.py which
showed partial faces with the adafruit lib.
"""
import time
import threading
from pathlib import Path

import numpy as np
import sounddevice as sd
from PIL import Image
from scipy.signal import resample_poly

from luma.core.interface.serial import spi as luma_spi
from luma.lcd.device import st7789 as luma_st7789

WINDOW_SAMPLES = 48000  # 3 sec at 16kHz
STATES = ["quiet", "chatter", "beak-grind", "contact-call", "angry", "alert"]


def find_voicehat() -> int:
    for i, d in enumerate(sd.query_devices()):
        n = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in n or "googlevoi" in n):
            return i
    raise RuntimeError("voicehat not found")


def main() -> None:
    print("starting mic")
    idx = find_voicehat()
    buffer = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
    lock = threading.Lock()

    def cb(indata, frames, t, status):
        nonlocal buffer
        mono = indata[:, 0].astype(np.float32) / 32768.0
        m16 = resample_poly(mono, 1, 3).astype(np.float32)
        with lock:
            n = len(m16)
            if n >= WINDOW_SAMPLES:
                buffer = m16[-WINDOW_SAMPLES:].copy()
            else:
                buffer = np.concatenate([buffer[n:], m16])

    stream = sd.InputStream(samplerate=48000, channels=2, dtype="int16",
                            blocksize=48000, device=idx, callback=cb)
    stream.start()
    time.sleep(0.5)

    print("init luma display (320x240 native landscape, rotate=1 = 90°)")
    serial = luma_spi(port=0, device=0, gpio_DC=25, gpio_RST=27,
                      bus_speed_hz=4_000_000)
    disp = luma_st7789(serial, width=320, height=240, rotate=1)

    print("loading faces (no PIL rotation — chip handles it)")
    faces = {}
    for state in STATES:
        path = Path.home() / "faces" / f"{state}.png"
        # Native 320x240 — but rotate=1 (90°) on chip means we should
        # actually pass 240x320 since the rotated framebuffer is portrait.
        # Try native 320x240 first; if it complains, we'll adjust.
        faces[state] = Image.open(path).convert("RGB")
        print(f"  loaded {state}: {faces[state].size}")

    print("\ncycling through 6 faces, 2s each, with mic active:")
    for state in STATES:
        print(f"  show {state}")
        t0 = time.perf_counter()
        try:
            disp.display(faces[state])
            print(f"    OK  ({(time.perf_counter()-t0)*1000:.0f} ms)")
        except Exception as e:
            print(f"    ERROR: {e}")
        time.sleep(2)

    stream.stop()
    stream.close()
    print("done")


if __name__ == "__main__":
    main()
