"""Render six 320x240 PNG faces using Apple Color Emoji on solid backgrounds.

The hybrid design: a bright solid-color background (so the screen reads at
a glance from across the room) with a large color emoji overlaid in the
center. If a partial-write display glitch ever recurs, the background
color alone still conveys the state.

Apple Color Emoji is an sbix bitmap font with embedded glyphs at fixed
sizes (20/32/40/48/64/96/160). PIL renders these via embedded_color=True;
we render at 160 (largest bitmap, best quality) and downscale to fit.

Run:
    python device/render_faces.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).parent / "faces"
SIZE = (320, 240)
EMOJI_FONT = "/System/Library/Fonts/Apple Color Emoji.ttc"
EMOJI_RENDER_SIZE = 160  # Apple Color Emoji's native bitmap size
EMOJI_TARGET_HEIGHT = 200  # final emoji height in the 240px frame

# All faces share a white background — the emoji's own color carries the
# state. Phone-style clean look.
WHITE_BG = (255, 255, 255)
FACES = [
    ("quiet",        "🤐", WHITE_BG),
    ("chatter",      "😊", WHITE_BG),
    ("beak-grind",   "😌", WHITE_BG),
    ("contact-call", "🤗", WHITE_BG),
    ("angry",        "😡", WHITE_BG),
    ("alert",        "😳", WHITE_BG),
]


def render_face(emoji: str, bg: tuple[int, int, int]) -> Image.Image:
    # Render emoji at native bitmap size on transparent canvas.
    font = ImageFont.truetype(EMOJI_FONT, EMOJI_RENDER_SIZE)
    sprite = Image.new("RGBA", (EMOJI_RENDER_SIZE * 2, EMOJI_RENDER_SIZE * 2), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(sprite)
    sdraw.text((0, 0), emoji, font=font, embedded_color=True)

    # Crop to the emoji's actual bounds so centering is accurate.
    bbox = sprite.getbbox()
    if bbox is not None:
        sprite = sprite.crop(bbox)

    # Scale to target height, preserving aspect ratio.
    scale = EMOJI_TARGET_HEIGHT / sprite.height
    target_w = int(round(sprite.width * scale))
    sprite = sprite.resize((target_w, EMOJI_TARGET_HEIGHT), Image.LANCZOS)

    # Composite onto solid-color background.
    canvas = Image.new("RGBA", SIZE, bg + (255,))
    px = (SIZE[0] - sprite.width) // 2
    py = (SIZE[1] - sprite.height) // 2
    canvas.alpha_composite(sprite, dest=(px, py))
    return canvas.convert("RGB")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for state, emoji, bg in FACES:
        out_path = OUT_DIR / f"{state}.png"
        render_face(emoji, bg).save(out_path)
        size_kb = out_path.stat().st_size / 1024
        print(f"  wrote {out_path}  ({SIZE[0]}x{SIZE[1]}, {size_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
