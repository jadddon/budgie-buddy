"""Time SPI writes with and without the mic stream to characterize the bug.

Hypothesis: kernel I2S DMA (used by the audio capture) contends with SPI
DMA (used by display writes), causing display.image() to be interrupted
mid-transaction. If true, image() durations will differ markedly between
no-mic and mic-active phases.
"""
from __future__ import annotations

import statistics
import time
from pathlib import Path

import sounddevice as sd
from PIL import Image

from display import ST7789Display

N_TRIALS = 10


def find_voicehat() -> int:
    for i, d in enumerate(sd.query_devices()):
        name = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in name or "googlevoi" in name):
            return i
    raise RuntimeError("voicehat not found")


def time_n_writes(disp_obj, img: Image.Image, n: int, label: str) -> list[float]:
    """Hammer disp.image() N times, timing each call to ms precision."""
    print(f"\n--- {label} ---")
    times = []
    for i in range(n):
        t0 = time.perf_counter()
        disp_obj._disp.image(img)
        dt_ms = (time.perf_counter() - t0) * 1000
        times.append(dt_ms)
        print(f"  [{i:02d}] image()  {dt_ms:6.1f} ms")
    return times


def summarize(times: list[float], label: str) -> None:
    print(f"\n{label} stats:")
    print(f"  n        = {len(times)}")
    print(f"  min      = {min(times):.1f} ms")
    print(f"  max      = {max(times):.1f} ms")
    print(f"  median   = {statistics.median(times):.1f} ms")
    print(f"  stdev    = {statistics.stdev(times) if len(times) > 1 else 0.0:.1f} ms")


def main() -> None:
    disp = ST7789Display(Path.home() / "faces", rotation=90)

    # Build two distinct test images so we can be sure each write is changing
    # something the chip can latch.
    img_a = Image.new("RGB", (240, 320), (255, 0, 0))   # red
    img_b = Image.new("RGB", (240, 320), (0, 255, 0))   # green

    # Phase 1: no mic
    times_no_mic = []
    for i in range(N_TRIALS):
        img = img_a if i % 2 == 0 else img_b
        t0 = time.perf_counter()
        disp._disp.image(img)
        times_no_mic.append((time.perf_counter() - t0) * 1000)
    print("== Phase 1: no mic ==")
    for i, t in enumerate(times_no_mic):
        print(f"  [{i:02d}]  {t:6.1f} ms")
    summarize(times_no_mic, "no-mic")

    # Phase 2: mic open BUT not yet started (allocated, not consuming)
    print("\n== Phase 2: opening InputStream (NOT started yet) ==")
    idx = find_voicehat()
    stream = sd.InputStream(
        samplerate=48000, channels=2, dtype="int16",
        blocksize=48000, device=idx,
        callback=lambda *a, **k: None,
    )
    times_open = []
    for i in range(N_TRIALS):
        img = img_a if i % 2 == 0 else img_b
        t0 = time.perf_counter()
        disp._disp.image(img)
        times_open.append((time.perf_counter() - t0) * 1000)
    for i, t in enumerate(times_open):
        print(f"  [{i:02d}]  {t:6.1f} ms")
    summarize(times_open, "open-not-started")

    # Phase 3: mic STARTED (DMA actively pumping I2S samples)
    print("\n== Phase 3: stream.start() — I2S DMA active ==")
    stream.start()
    time.sleep(0.5)  # let it stabilize
    times_active = []
    for i in range(N_TRIALS):
        img = img_a if i % 2 == 0 else img_b
        t0 = time.perf_counter()
        disp._disp.image(img)
        times_active.append((time.perf_counter() - t0) * 1000)
    for i, t in enumerate(times_active):
        print(f"  [{i:02d}]  {t:6.1f} ms")
    summarize(times_active, "stream-active")

    # Phase 4: stop mic, see if recovery is immediate
    print("\n== Phase 4: stream.stop() — DMA halted ==")
    stream.stop()
    time.sleep(0.5)
    times_after = []
    for i in range(N_TRIALS):
        img = img_a if i % 2 == 0 else img_b
        t0 = time.perf_counter()
        disp._disp.image(img)
        times_after.append((time.perf_counter() - t0) * 1000)
    for i, t in enumerate(times_after):
        print(f"  [{i:02d}]  {t:6.1f} ms")
    summarize(times_after, "after-stop")

    stream.close()

    print("\n==== Summary table ====")
    print(f"{'phase':<22} {'min':>7} {'med':>7} {'max':>7} {'stdev':>7}")
    for label, ts in [
        ("no-mic", times_no_mic),
        ("stream-open-not-started", times_open),
        ("stream-active", times_active),
        ("stream-stopped", times_after),
    ]:
        sd_v = statistics.stdev(ts) if len(ts) > 1 else 0.0
        print(f"{label:<22} {min(ts):>7.1f} {statistics.median(ts):>7.1f} "
              f"{max(ts):>7.1f} {sd_v:>7.1f}")


if __name__ == "__main__":
    main()
