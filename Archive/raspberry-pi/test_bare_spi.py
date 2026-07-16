"""Bare-bones SPI test. No display.py, no luma, no audio, no abstraction.

Init the ST7789, fill the screen with a single solid red, sleep 5s.
If this comes out as torn lines, the bug is in the SPI / kernel layer,
not in our PIL/numpy/encoding code.
"""
import time
import lgpio
import spidev

DC = 25
RST = 27

print("opening lgpio")
h = lgpio.gpiochip_open(0)
lgpio.gpio_claim_output(h, DC, 0)
lgpio.gpio_claim_output(h, RST, 1)

print("opening spidev (port=0, device=0, 4MHz)")
spi = spidev.SpiDev()
spi.open(0, 0)
spi.max_speed_hz = 4_000_000
spi.mode = 0

def cmd(b):
    lgpio.gpio_write(h, DC, 0)
    spi.writebytes([b])

def data(b):
    lgpio.gpio_write(h, DC, 1)
    if isinstance(b, int):
        spi.writebytes([b])
    else:
        spi.writebytes2(b)

print("hardware reset")
lgpio.gpio_write(h, RST, 1); time.sleep(0.05)
lgpio.gpio_write(h, RST, 0); time.sleep(0.05)
lgpio.gpio_write(h, RST, 1); time.sleep(0.15)

print("init panel")
cmd(0x36); data(0x60)         # MADCTL: landscape MV|MX
cmd(0x3A); data(0x05)         # 16bpp RGB565
cmd(0xB2); data(bytes([0x0C, 0x0C, 0x00, 0x33, 0x33]))
cmd(0xB7); data(0x35)
cmd(0xBB); data(0x19)
cmd(0xC0); data(0x2C)
cmd(0xC2); data(0x01)
cmd(0xC3); data(0x12)
cmd(0xC4); data(0x20)
cmd(0xC6); data(0x0F)
cmd(0xD0); data(bytes([0xA4, 0xA1]))
cmd(0xE0); data(bytes([0xD0,0x04,0x0D,0x11,0x13,0x2B,0x3F,0x54,0x4C,0x18,0x0D,0x0B,0x1F,0x23]))
cmd(0xE1); data(bytes([0xD0,0x04,0x0C,0x11,0x13,0x2C,0x3F,0x44,0x51,0x2F,0x1F,0x1F,0x20,0x23]))
cmd(0x21)  # IPS inversion ON
cmd(0x11); time.sleep(0.12)   # sleep out
cmd(0x29)                      # display ON

W, H = 320, 240
print(f"set window 0,0 to {W-1},{H-1}")
cmd(0x2A); data(bytes([0,0,(W-1)>>8,(W-1)&0xFF]))  # CASET
cmd(0x2B); data(bytes([0,0,(H-1)>>8,(H-1)&0xFF]))  # RASET
cmd(0x2C)                                            # RAMWR

# Red in RGB565 BE: r=0xF8, g+b=0, top byte=0xF8, bottom byte=0x00
print(f"writing {W*H*2} bytes of solid red")
red_pixel = bytes([0xF8, 0x00])
red_frame = red_pixel * (W * H)
print(f"  frame is {len(red_frame)} bytes")

# Hold DC high for the whole transfer
lgpio.gpio_write(h, DC, 1)
t0 = time.perf_counter()
# Send in 4096-byte chunks via writebytes2
CHUNK = 4096
for i in range(0, len(red_frame), CHUNK):
    spi.writebytes2(red_frame[i:i+CHUNK])
elapsed = (time.perf_counter() - t0) * 1000
print(f"  {elapsed:.0f} ms")

print("sleeping 5s — screen should be SOLID RED")
time.sleep(5)

spi.close()
lgpio.gpiochip_close(h)
print("done")
