"""Isolate mic-vs-SPI contention.

Opens the I2S mic InputStream (just like device.py does) but ignores its
data, while alternating the display between two faces every 3 seconds.
If the screen updates cleanly, the mic stream alone isn't interfering. If
it glitches, we've reproduced the bug with everything else stripped out.
"""
from pathlib import Path
import time
import sounddevice as sd
from display import ST7789Display


def find_voicehat_index() -> int:
    for i, d in enumerate(sd.query_devices()):
        name = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in name or "googlevoi" in name):
            return i
    raise RuntimeError("voicehat not found")


def main():
    print("init display")
    d = ST7789Display(Path.home() / "faces", rotation=90)

    print("show quiet (no mic yet)")
    d.show("quiet")
    time.sleep(3)

    print("show angry (no mic yet)")
    d.show("angry")
    time.sleep(3)

    print("opening mic stream")
    idx = find_voicehat_index()
    stream = sd.InputStream(samplerate=48000, channels=2, dtype="int16",
                            blocksize=48000, device=idx,
                            callback=lambda *a, **k: None)
    stream.start()
    print("mic stream started — now alternating display")

    for i in range(6):
        state = "quiet" if i % 2 == 0 else "angry"
        print(f"  [{i}] show {state}")
        d.show(state)
        time.sleep(3)

    print("closing")
    stream.stop()
    stream.close()


if __name__ == "__main__":
    main()
