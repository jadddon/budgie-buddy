"""Send the angry face PNG via two paths to isolate where the corruption is.

Path A: load PNG, encode fresh, send via _data (no cache, no PIL reuse).
Path B: load PNG, byte-by-byte hand-build the RGB565 buffer, send via _data.

If A fails but B works → bug is in _encode_face (numpy/byteswap).
If both fail → bug is in _data when data varies.
"""
import time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent))
from display import ST7789Display
from PIL import Image

disp = ST7789Display(Path.home() / "faces", rotation=90)
img = Image.open(Path.home() / "faces" / "angry.png").convert("RGB")
W, H = disp.width, disp.height
if img.size != (W, H):
    img = img.resize((W, H))

print("=== Path A: _encode_face (numpy / byteswap) ===")
enc_a = disp._encode_face(img)
print(f"  encoded {len(enc_a)} bytes; first 20: {enc_a[:20].hex(' ')}")
disp._set_window(0, 0, W - 1, H - 1)
disp._data(enc_a)
print("  shown — sleep 5s")
time.sleep(5)

print("=== Path B: pure Python loop, no numpy ===")
pixels = list(img.getdata())
buf = bytearray(W * H * 2)
for i, (r, g, b) in enumerate(pixels):
    v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
    buf[2 * i] = (v >> 8) & 0xFF
    buf[2 * i + 1] = v & 0xFF
enc_b = bytes(buf)
print(f"  encoded {len(enc_b)} bytes; first 20: {enc_b[:20].hex(' ')}")
print(f"  match Path A? {enc_a == enc_b}")
disp._set_window(0, 0, W - 1, H - 1)
disp._data(enc_b)
print("  shown — sleep 5s")
time.sleep(5)

disp.close()
print("done")
