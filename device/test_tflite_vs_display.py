"""Check if TFLite/XNNPACK loading alone is what corrupts SPI writes.

No audio, no inference loop — just: load YAMNet → init display → show faces.
If THIS shows partial renders, XNNPACK threads are the culprit.
If renders are clean, the bug needs the audio path too.
"""
import time
from pathlib import Path
from PIL import Image

from inference import Pipeline
from luma.core.interface.serial import spi as luma_spi
from luma.lcd.device import st7789 as luma_st7789


def main() -> None:
    print("Loading pipeline (TFLite + XNNPACK)...")
    pipeline = Pipeline(
        Path.home() / "yamnet.tflite",
        Path.home() / "classifier.npz",
    )
    pipeline.warmup()
    print("  warmup done")

    print("Init display (rotate=2)")
    serial = luma_spi(port=0, device=0, gpio_DC=25, gpio_RST=27,
                      bus_speed_hz=4_000_000)
    disp = luma_st7789(serial, width=320, height=240, rotate=2)

    states = ["quiet", "chatter", "beak-grind", "contact-call", "angry", "alert"]
    faces = {s: Image.open(Path.home() / "faces" / f"{s}.png").convert("RGB")
             for s in states}

    print("\nCycling 6 faces (NO mic, just TFLite-loaded), 2s each:")
    for s in states:
        print(f"  show {s}")
        disp.display(faces[s])
        time.sleep(2)
    print("done")


if __name__ == "__main__":
    main()
