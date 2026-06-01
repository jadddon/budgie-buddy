"""Same as test_audio_vs_display but with FULL close + 1s drain between writes.

This mimics the new device.py strategy: stream.stop()+close(), wait 1s for
I2S clock to spin down, do SPI write, brief delay, recreate stream.
"""
import sys, time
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


def cb(indata, frames, time_info, status):
    mono = indata[:, 0].astype(np.float32) / 32768.0
    _ = resample_poly(mono, 1, 3).astype(np.float32)


def make_stream(idx):
    return sd.InputStream(
        samplerate=NATIVE_RATE, channels=2, dtype="int16",
        blocksize=HOP_SAMPLES_NATIVE, device=idx, callback=cb,
    )


def main():
    idx = find_voicehat()
    stream = make_stream(idx)
    stream.start()
    time.sleep(0.5)
    print("mic running (will be closed during each display write)")

    disp = ST7789Display(Path.home() / "faces", rotation=90, spi_baudrate=8_000_000)
    print("display init done")

    print("\n>>> WATCH PI SCREEN, 3s countdown <<<")
    for s in [3,2,1]: print(f"  {s}..."); time.sleep(1)

    for cycle in range(2):
        for state in STATES:
            try:
                # FULL close — release ALSA
                stream.stop()
                stream.close()
                time.sleep(1.0)  # let I2S bit clock fully spin down

                t0 = time.perf_counter()
                disp.show(state)
                ms = (time.perf_counter() - t0) * 1000
                time.sleep(0.2)

                # Reopen stream
                stream = make_stream(idx)
                stream.start()
                print(f"  [{cycle}] {state} ({ms:.0f}ms write, ~2.3s audio gap)")
            except Exception as e:
                print(f"  [{cycle}] {state} ERROR: {e}")
            time.sleep(2)

    stream.stop()
    stream.close()
    disp.close()
    print("done")


if __name__ == "__main__":
    main()
