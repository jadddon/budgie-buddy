"""Direct-SPI ST7789 driver + diagnostic for the Waveshare 2" panel.

Bypasses luma.lcd entirely — uses spidev + lgpio per PI_BRINGUP.md plan.
Goal: prove the panel can be fully addressed, then diagnose where the
partial-render bug lives (driver-level vs. PNG conversion vs. luma config).

The diagnostic cycles:
  1. red, green, blue full-screen fills (proves pixel addressing)
  2. white border + diagonal line + crosshair (proves coordinate system)
  3. each face PNG (proves end-to-end pipeline)

Each step is held 2.5s and printed to stdout so the user can correlate
log output with what's on the screen.

Wiring (per project spec):
  SPI MOSI = GPIO 10 (pin 19)
  SPI SCLK = GPIO 11 (pin 23)
  CS       = GPIO  8 (pin 24, CE0 - hardware SPI handles this)
  DC       = GPIO 25 (pin 22)
  RST      = GPIO 27 (pin 13)
  BL       = 3.3V on pin 17 (always-on, not driven)

Run on Pi:
  python st7789_diag.py [--width 320 --height 240 --rotation 0]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import lgpio
import spidev
from PIL import Image

DC_PIN = 25
RST_PIN = 27
SPI_BUS = 0
SPI_DEVICE = 0
SPI_SPEED_HZ = 24_000_000  # ST7789 spec allows up to ~62 MHz; 24 is safe

# MADCTL bits
MADCTL_MY = 0x80
MADCTL_MX = 0x40
MADCTL_MV = 0x20
MADCTL_ML = 0x10
MADCTL_RGB = 0x00
MADCTL_BGR = 0x08

# Per Waveshare 2" sample driver: landscape uses 0x70 (MV|MX|MY).
ROTATION_MADCTL = {
    0:   MADCTL_MX | MADCTL_MY,            # portrait
    90:  MADCTL_MV | MADCTL_MX,            # landscape (right-handed)
    180: 0x00,                              # portrait inverted
    270: MADCTL_MV | MADCTL_MY,            # landscape (left-handed)
}


class ST7789Direct:
    def __init__(self, width: int, height: int, rotation: int):
        if rotation not in ROTATION_MADCTL:
            raise ValueError(f"rotation must be 0/90/180/270, got {rotation}")
        self.width = width
        self.height = height
        self.rotation = rotation

        self.h = lgpio.gpiochip_open(0)
        lgpio.gpio_claim_output(self.h, DC_PIN, 0)
        lgpio.gpio_claim_output(self.h, RST_PIN, 1)

        self.spi = spidev.SpiDev()
        self.spi.open(SPI_BUS, SPI_DEVICE)
        self.spi.max_speed_hz = SPI_SPEED_HZ
        self.spi.mode = 0

        self._reset()
        self._init_panel()

    def _reset(self) -> None:
        lgpio.gpio_write(self.h, RST_PIN, 1)
        time.sleep(0.05)
        lgpio.gpio_write(self.h, RST_PIN, 0)
        time.sleep(0.05)
        lgpio.gpio_write(self.h, RST_PIN, 1)
        time.sleep(0.15)

    def _cmd(self, byte: int) -> None:
        lgpio.gpio_write(self.h, DC_PIN, 0)
        self.spi.writebytes([byte])

    def _data(self, data) -> None:
        lgpio.gpio_write(self.h, DC_PIN, 1)
        if isinstance(data, int):
            self.spi.writebytes([data])
        else:
            # writebytes2 supports large buffers efficiently; chunk to 4096
            # to stay within spidev's safe transfer size.
            mv = memoryview(data)
            CHUNK = 4096
            for i in range(0, len(mv), CHUNK):
                self.spi.writebytes2(mv[i:i + CHUNK])

    def _init_panel(self) -> None:
        # Standard ST7789 init sequence, derived from Waveshare 2" sample.
        self._cmd(0x36); self._data(ROTATION_MADCTL[self.rotation] | MADCTL_RGB)
        self._cmd(0x3A); self._data(0x05)  # 16-bit RGB565

        # Porch control
        self._cmd(0xB2); self._data(bytes([0x0C, 0x0C, 0x00, 0x33, 0x33]))
        # Gate control
        self._cmd(0xB7); self._data(0x35)
        # VCOM setting
        self._cmd(0xBB); self._data(0x19)
        # LCM control
        self._cmd(0xC0); self._data(0x2C)
        # VDV/VRH command enable
        self._cmd(0xC2); self._data(0x01)
        # VRH set
        self._cmd(0xC3); self._data(0x12)
        # VDV set
        self._cmd(0xC4); self._data(0x20)
        # Frame rate control
        self._cmd(0xC6); self._data(0x0F)
        # Power control 1
        self._cmd(0xD0); self._data(bytes([0xA4, 0xA1]))
        # Positive voltage gamma control
        self._cmd(0xE0); self._data(bytes([
            0xD0, 0x04, 0x0D, 0x11, 0x13, 0x2B, 0x3F, 0x54,
            0x4C, 0x18, 0x0D, 0x0B, 0x1F, 0x23,
        ]))
        # Negative voltage gamma control
        self._cmd(0xE1); self._data(bytes([
            0xD0, 0x04, 0x0C, 0x11, 0x13, 0x2C, 0x3F, 0x44,
            0x51, 0x2F, 0x1F, 0x1F, 0x20, 0x23,
        ]))
        self._cmd(0x21)  # Inversion ON (required for IPS)
        self._cmd(0x11)  # Sleep out
        time.sleep(0.12)
        self._cmd(0x29)  # Display ON

    def _set_window(self, x0: int, y0: int, x1: int, y1: int) -> None:
        self._cmd(0x2A)  # CASET
        self._data(bytes([(x0 >> 8) & 0xFF, x0 & 0xFF,
                          (x1 >> 8) & 0xFF, x1 & 0xFF]))
        self._cmd(0x2B)  # RASET
        self._data(bytes([(y0 >> 8) & 0xFF, y0 & 0xFF,
                          (y1 >> 8) & 0xFF, y1 & 0xFF]))
        self._cmd(0x2C)  # RAMWR

    def display(self, img: Image.Image) -> None:
        if img.size != (self.width, self.height):
            img = img.resize((self.width, self.height))
        if img.mode != "RGB":
            img = img.convert("RGB")
        self._set_window(0, 0, self.width - 1, self.height - 1)

        # Convert PIL RGB to ST7789 RGB565 big-endian
        import numpy as np
        arr = np.asarray(img, dtype=np.uint8)
        r = (arr[..., 0] >> 3).astype(np.uint16)
        g = (arr[..., 1] >> 2).astype(np.uint16)
        b = (arr[..., 2] >> 3).astype(np.uint16)
        rgb565 = (r << 11) | (g << 5) | b
        # Big-endian byte order (high byte first)
        be = rgb565.byteswap().tobytes() if sys.byteorder == "little" else rgb565.tobytes()
        self._data(be)

    def fill(self, r: int, g: int, b: int) -> None:
        img = Image.new("RGB", (self.width, self.height), (r, g, b))
        self.display(img)

    def close(self) -> None:
        try:
            self.spi.close()
        except Exception:
            pass
        try:
            lgpio.gpiochip_close(self.h)
        except Exception:
            pass


def diagnostic(width: int, height: int, rotation: int) -> None:
    print(f"opening ST7789 direct  {width}x{height} rotate={rotation}")
    disp = ST7789Direct(width, height, rotation)
    try:
        for label, rgb in [("RED",   (255, 0, 0)),
                           ("GREEN", (0, 255, 0)),
                           ("BLUE",  (0, 0, 255))]:
            print(f"  fill {label}")
            disp.fill(*rgb)
            time.sleep(2.5)

        print("  pattern: white border + diagonal + crosshair on black")
        img = Image.new("RGB", (width, height), (0, 0, 0))
        from PIL import ImageDraw
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, width - 1, height - 1], outline=(255, 255, 255), width=2)
        d.line([0, 0, width - 1, height - 1], fill=(255, 255, 0), width=2)
        d.line([width - 1, 0, 0, height - 1], fill=(0, 255, 255), width=2)
        d.line([width // 2, 0, width // 2, height - 1], fill=(255, 0, 255), width=1)
        d.line([0, height // 2, width - 1, height // 2], fill=(255, 0, 255), width=1)
        d.ellipse([width // 2 - 8, height // 2 - 8,
                   width // 2 + 8, height // 2 + 8], outline=(255, 255, 255), width=2)
        disp.display(img)
        time.sleep(3.0)

        faces_dir = Path.home() / "faces"
        for state in ["chatter", "angry", "alert", "beak-grind", "contact-call", "quiet"]:
            p = faces_dir / f"{state}.png"
            if not p.exists():
                continue
            print(f"  face {state}")
            disp.display(Image.open(p))
            time.sleep(2.0)
    finally:
        disp.close()
        print("done")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--width", type=int, default=320)
    p.add_argument("--height", type=int, default=240)
    p.add_argument("--rotation", type=int, default=90, choices=[0, 90, 180, 270])
    return p.parse_args()


if __name__ == "__main__":
    args = parse_args()
    diagnostic(args.width, args.height, args.rotation)
