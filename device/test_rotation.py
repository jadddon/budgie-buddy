"""Cycle through all 4 chip rotations to find which is right-side up.

Each rotation shows the chatter (😊) face for 4 seconds with a rotation
label so you can identify which value is correct. Watch the screen and
remember the number when the face is upright + landscape.
"""
import time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from luma.core.interface.serial import spi as luma_spi
from luma.lcd.device import st7789 as luma_st7789


def main() -> None:
    base = Image.open(Path.home() / "faces" / "chatter.png").convert("RGB")

    for rot in (0, 1, 2, 3):
        # Annotate which rotation is being shown
        img = base.copy()
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 40)
        except Exception:
            font = ImageFont.load_default()
        draw.text((20, 20), f"rotate={rot}", font=font, fill=(255, 255, 255))

        print(f"\nShowing rotate={rot}")
        serial = luma_spi(port=0, device=0, gpio_DC=25, gpio_RST=27,
                          bus_speed_hz=4_000_000)
        disp = luma_st7789(serial, width=320, height=240, rotate=rot)
        disp.display(img)
        time.sleep(0.3)
        disp.display(img)  # double-show for stability
        time.sleep(4)


if __name__ == "__main__":
    main()
