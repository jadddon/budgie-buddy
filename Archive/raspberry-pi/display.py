"""Display backends for Budgie Buddy.

Three implementations of a tiny `Display` protocol:

  - `ST7789Display`: real Waveshare 2" SPI display on the Pi.
  - `FileDisplay`: writes the would-be-displayed PNG to a directory; used
    by the offline replay test.
  - `ConsoleDisplay`: prints state changes; used for debugging without
    hardware.

All three preload the face PNGs at __init__ time so `show()` is cheap.

`rotation` is in degrees: 0, 90, 180, 270. PNGs are 320x240 (landscape
native); the chip's MADCTL register handles physical rotation so we don't
do any PIL rotation in software.
"""

from __future__ import annotations

import socket
import sys
import time
from pathlib import Path
from typing import Protocol

from PIL import Image


STATES = ["quiet", "chatter", "beak-grind", "contact-call", "angry", "alert"]


def _load_faces(faces_dir: Path) -> dict[str, Image.Image]:
    """Load face PNGs at native 320x240. No PIL rotation — chip handles it."""
    out = {}
    for state in STATES:
        path = faces_dir / f"{state}.png"
        if not path.exists():
            raise FileNotFoundError(f"missing face PNG: {path}")
        out[state] = Image.open(path).convert("RGB")
    return out


class Display(Protocol):
    def show(self, state: str) -> None: ...
    def close(self) -> None: ...


class ConsoleDisplay:
    EMOJI = {
        "quiet": "🤐", "chatter": "😊", "beak-grind": "😌",
        "contact-call": "🤗", "angry": "😡", "alert": "😳",
    }

    def __init__(self, faces_dir: Path, rotation: int = 0):
        # Loaded for parity (and to surface missing-file errors at init)
        self._faces = _load_faces(faces_dir)

    def show(self, state: str) -> None:
        print(f"[{time.strftime('%H:%M:%S')}] {self.EMOJI.get(state, '?')}  {state}",
              flush=True)

    def close(self) -> None:
        pass


class FileDisplay:
    """Writes one PNG per show() call. Used by the offline replay test."""

    def __init__(self, faces_dir: Path, out_dir: Path, rotation: int = 0):
        self.faces = _load_faces(faces_dir)
        self.out_dir = out_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.frame_index = 0
        self.frames: list[tuple[int, str, Path]] = []

    def show(self, state: str) -> None:
        if state not in self.faces:
            raise KeyError(f"unknown state {state!r}")
        path = self.out_dir / f"frame_{self.frame_index:04d}_{state}.png"
        self.faces[state].save(path)
        self.frames.append((self.frame_index, state, path))
        self.frame_index += 1

    def close(self) -> None:
        pass


class ST7789Display:
    """Pi-side ST7789 via direct spidev + lgpio. Per project wiring:

        SPI MOSI = GPIO 10 (pin 19)
        SPI SCLK = GPIO 11 (pin 23)
        CS       = GPIO  8 (CE0,  pin 24)
        DC       = GPIO 25 (pin 22)
        RST      = GPIO 27 (pin 13)
        BL       = 3.3V    (pin 17, always-on, no PWM)

    Direct driver (not luma.lcd, not adafruit_rgb_display): luma triggered
    only partial-screen renders (~1/5 of the panel) on the Waveshare 2"
    ST7789VW; adafruit chunked SPI into 4KB pieces that got clobbered by
    concurrent audio DMA. Direct spidev with the panel's own init
    sequence + 4KB-chunked pixel pushes via writebytes2 reliably fills
    the full 320x240 frame buffer.

    Rotation is set by MADCTL during init (chip-side, not PIL).
    """

    # MADCTL value per rotation, matching the Waveshare 2" sample driver.
    _MADCTL = {
        0:   0xC0,  # MX | MY                (portrait)
        90:  0x60,  # MV | MX                (landscape, right-handed)
        180: 0x00,  #                        (portrait inverted)
        270: 0xA0,  # MV | MY                (landscape, left-handed)
    }
    _DC_PIN = 25
    _RST_PIN = 27
    _SPI_BUS = 0
    _SPI_DEVICE = 0

    def __init__(
        self,
        faces_dir: Path,
        rotation: int = 0,
        spi_baudrate: int = 8_000_000,
    ):
        if rotation not in self._MADCTL:
            raise ValueError(f"rotation must be 0/90/180/270, got {rotation}")

        # Defer hardware imports so this module is importable on the Mac.
        import lgpio
        import spidev
        self._lgpio = lgpio
        self._spidev = spidev

        self.faces = _load_faces(faces_dir)
        self.rotation = rotation
        # Landscape rotations (90, 270) → 320 wide x 240 tall.
        # Portrait rotations (0, 180)  → 240 wide x 320 tall.
        if rotation in (90, 270):
            self.width, self.height = 320, 240
        else:
            self.width, self.height = 240, 320

        # Pre-encode every face as ST7789 RGB565 big-endian bytes so show()
        # is just CASET/RASET/RAMWR + a bulk SPI write — no PIL/numpy work
        # on the hot path. Each cache entry is ~150KB; six faces = ~900KB,
        # comfortable in the Pi's RAM budget.
        self._encoded: dict[str, bytes] = {
            state: self._encode_face(img) for state, img in self.faces.items()
        }

        self._h = lgpio.gpiochip_open(0)
        lgpio.gpio_claim_output(self._h, self._DC_PIN, 0)
        lgpio.gpio_claim_output(self._h, self._RST_PIN, 1)

        self._spi = spidev.SpiDev()
        self._spi.open(self._SPI_BUS, self._SPI_DEVICE)
        self._spi.max_speed_hz = spi_baudrate
        self._spi.mode = 0

        self._reset()
        self._init_panel()

    def _reset(self) -> None:
        self._lgpio.gpio_write(self._h, self._RST_PIN, 1)
        time.sleep(0.05)
        self._lgpio.gpio_write(self._h, self._RST_PIN, 0)
        time.sleep(0.05)
        self._lgpio.gpio_write(self._h, self._RST_PIN, 1)
        time.sleep(0.15)

    def _cmd(self, byte: int) -> None:
        self._lgpio.gpio_write(self._h, self._DC_PIN, 0)
        self._spi.writebytes([byte])

    def _data(self, payload) -> None:
        self._lgpio.gpio_write(self._h, self._DC_PIN, 1)
        if isinstance(payload, int):
            self._spi.writebytes([payload])
            return
        # Requires kernel spidev.bufsiz=262144 in /boot/firmware/cmdline.txt
        # so a full 153,600-byte frame goes as one atomic SPI transfer with
        # CS held down — audio I2S DMA can't interleave bytes mid-frame.
        # Fall back to 65,536-byte chunks if buffer is exceeded.
        try:
            self._spi.writebytes2(payload)
        except (OSError, IOError):
            mv = memoryview(payload)
            CHUNK = 65536
            for i in range(0, len(mv), CHUNK):
                self._spi.writebytes2(mv[i:i + CHUNK])

    def _init_panel(self) -> None:
        # Standard ST7789 init sequence (Waveshare 2" sample-derived).
        self._cmd(0x36); self._data(self._MADCTL[self.rotation])  # MADCTL
        self._cmd(0x3A); self._data(0x05)                          # 16bpp RGB565
        self._cmd(0xB2); self._data(bytes([0x0C, 0x0C, 0x00, 0x33, 0x33]))
        self._cmd(0xB7); self._data(0x35)
        self._cmd(0xBB); self._data(0x19)
        self._cmd(0xC0); self._data(0x2C)
        self._cmd(0xC2); self._data(0x01)
        self._cmd(0xC3); self._data(0x12)
        self._cmd(0xC4); self._data(0x20)
        self._cmd(0xC6); self._data(0x0F)
        self._cmd(0xD0); self._data(bytes([0xA4, 0xA1]))
        self._cmd(0xE0); self._data(bytes([
            0xD0, 0x04, 0x0D, 0x11, 0x13, 0x2B, 0x3F, 0x54,
            0x4C, 0x18, 0x0D, 0x0B, 0x1F, 0x23,
        ]))
        self._cmd(0xE1); self._data(bytes([
            0xD0, 0x04, 0x0C, 0x11, 0x13, 0x2C, 0x3F, 0x44,
            0x51, 0x2F, 0x1F, 0x1F, 0x20, 0x23,
        ]))
        self._cmd(0x21)              # IPS inversion ON
        self._cmd(0x11); time.sleep(0.12)  # sleep out
        self._cmd(0x29)              # display ON

    def _set_window(self, x0: int, y0: int, x1: int, y1: int) -> None:
        self._cmd(0x2A)  # CASET
        self._data(bytes([(x0 >> 8) & 0xFF, x0 & 0xFF,
                          (x1 >> 8) & 0xFF, x1 & 0xFF]))
        self._cmd(0x2B)  # RASET
        self._data(bytes([(y0 >> 8) & 0xFF, y0 & 0xFF,
                          (y1 >> 8) & 0xFF, y1 & 0xFF]))
        self._cmd(0x2C)  # RAMWR

    def _encode_face(self, img) -> bytes:
        if img.size != (self.width, self.height):
            img = img.resize((self.width, self.height))
        if img.mode != "RGB":
            img = img.convert("RGB")
        import numpy as np
        arr = np.asarray(img, dtype=np.uint8)
        r = (arr[..., 0] >> 3).astype(np.uint16)
        g = (arr[..., 1] >> 2).astype(np.uint16)
        b = (arr[..., 2] >> 3).astype(np.uint16)
        rgb565 = (r << 11) | (g << 5) | b
        # ST7789 expects big-endian RGB565 over SPI.
        if sys.byteorder == "little":
            return rgb565.byteswap().tobytes()
        return rgb565.tobytes()

    def show(self, state: str) -> None:
        if state not in self._encoded:
            raise KeyError(f"unknown state {state!r}")
        self._set_window(0, 0, self.width - 1, self.height - 1)
        self._data(self._encoded[state])

    def close(self) -> None:
        try:
            self._spi.close()
        except Exception:
            pass
        try:
            self._lgpio.gpiochip_close(self._h)
        except Exception:
            pass


class BroadcastingDisplay:
    """Decorator that wraps any Display and also fires a UDP packet on show().

    Lets a Mac-side viewer mirror the Pi's intended state in real time so
    we can compare "what the device thinks it's showing" against "what the
    SPI display actually rendered" — invaluable for diagnosing whether a
    bad frame came from state logic vs. the display hardware/driver.

    Wire format: a single UDP packet per show() call containing
    "<frame_num>:<state>" as UTF-8. Frame number lets the viewer detect
    drops; UDP is fine on LAN and a missed update is harmless (next
    state change resyncs).
    """

    def __init__(self, inner: "Display", host: str, port: int):
        self._inner = inner
        self._host = host
        self._port = port
        self._frame = 0
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if host in ("255.255.255.255", "<broadcast>"):
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    def show(self, state: str) -> None:
        self._inner.show(state)
        try:
            payload = f"{self._frame}:{state}".encode("utf-8")
            self._sock.sendto(payload, (self._host, self._port))
            self._frame += 1
        except Exception:
            # Mirror is best-effort — never let it break the real display.
            pass

    def close(self) -> None:
        try:
            self._sock.close()
        except Exception:
            pass
        self._inner.close()


def make_display(
    kind: str,
    faces_dir: Path,
    rotation: int = 0,
    out_dir: Path | None = None,
) -> Display:
    """Factory selected by --display CLI flag."""
    if kind == "st7789":
        return ST7789Display(faces_dir, rotation=rotation)
    if kind == "console":
        return ConsoleDisplay(faces_dir, rotation=rotation)
    if kind == "file":
        if out_dir is None:
            raise ValueError("file display requires out_dir")
        return FileDisplay(faces_dir, out_dir=out_dir, rotation=rotation)
    raise ValueError(f"unknown display kind: {kind}")
