#!/usr/bin/env python3
"""Rasterise the six mood emoji into bundled PNGs for the iOS app.

Same idea as device/render_faces.py (which did this for the ST7789 panel), but
transparent and high-res instead of 240x240 on white.

Why not just `Text("😊")` in SwiftUI? Because that depends on the system emoji
font being present, and it isn't always — the iOS Simulator ships without Apple
Color Emoji, so every face renders as a "?" box. Bundling the glyphs makes the
app render identically on the simulator, on any device, and on any iOS version,
and guarantees the faces match the ones the plush showed.

Output: ios/BudgieBuddy/Resources/faces/<state>.png  (1024x1024, transparent)
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageFont, ImageDraw

PROJECT = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT / "ios" / "BudgieBuddy" / "Resources" / "faces"

EMOJI_FONT = "/System/Library/Fonts/Apple Color Emoji.ttc"
NATIVE_SIZE = 160     # Apple Color Emoji only has a 160px bitmap strike
TARGET = 512          # the bubble draws it at ~140pt, i.e. ~420px @3x — 512 is ample

# Must match BudgieMood.emoji in the Swift app, and device/render_faces.py.
FACES = [
    ("quiet", "🤐"),
    ("chatter", "😊"),
    ("beak-grind", "😌"),
    ("contact-call", "🤗"),
    ("angry", "😡"),
    ("alert", "😳"),
]


def render(emoji: str) -> Image.Image:
    font = ImageFont.truetype(EMOJI_FONT, NATIVE_SIZE)
    sprite = Image.new("RGBA", (NATIVE_SIZE * 2, NATIVE_SIZE * 2), (0, 0, 0, 0))
    ImageDraw.Draw(sprite).text((0, 0), emoji, font=font, embedded_color=True)

    # Crop to the glyph's actual ink so every face is centred and the same size.
    bbox = sprite.getbbox()
    if bbox is None:
        raise SystemExit(f"{emoji!r} rendered nothing — is the emoji font readable?")
    sprite = sprite.crop(bbox)

    # Square it off, preserving aspect, then scale to TARGET.
    side = max(sprite.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(sprite, ((side - sprite.width) // 2, (side - sprite.height) // 2))
    return square.resize((TARGET, TARGET), Image.LANCZOS)


def main() -> int:
    if not Path(EMOJI_FONT).exists():
        print(f"missing {EMOJI_FONT}")
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for state, emoji in FACES:
        img = render(emoji)
        path = OUT_DIR / f"{state}.png"
        img.save(path, optimize=True)
        print(f"  {emoji}  {state:<13} -> {path.name} ({path.stat().st_size // 1024} KB)")

    print(f"\n✓ {len(FACES)} faces -> {OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
