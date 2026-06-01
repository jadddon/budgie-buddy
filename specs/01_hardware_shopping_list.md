# Budgie Mood Classifier — Hardware Shopping List

Everything needed to assemble the device. Total cost: roughly **$60-80** depending on which options you pick.

Prices and links current as of late April 2026. Amazon listings change — if a link is dead, search the product name.

---

## Required components

### 1. The computer

**Raspberry Pi Zero 2 WH (with pre-soldered header)** — ~$22

Get the **WH** version, not the regular Zero 2 W. The "H" means it ships with a 40-pin GPIO header already soldered on. Without it, you'd need to solder one yourself to plug in the display HAT, which is a pain and a failure point if you've never soldered.

- [Raspberry Pi Zero 2 WH on Amazon](https://www.amazon.com/Raspberry-Pi-Zero-2-WH/dp/B0DB2JBD9C)

### 2. The microphone

**INMP441 I2S MEMS microphone** — ~$8 for a 3-pack

This is the right mic: digital I2S output (clean signal, no analog noise), good signal-to-noise ratio for close-range bird sounds, runs on 3.3V which the Pi provides directly. Sold in multipacks because they're cheap and you might fry one.

- [AITRIP 3-Pack INMP441 with jumper cables on Amazon](https://www.amazon.com/AITRIPAITRIP-AITRIP-Omnidirectional-Microphone-Interface/dp/B0972XP1YS) — get the version with the female-to-female Dupont cables included; it saves a separate purchase

### 3. The display

**Adafruit Mini PiTFT 1.3" 240×240** — ~$15-20

This is the easiest path. It's a HAT — it just snaps directly onto the Pi's GPIO header. No wiring, no soldering, no breadboard. 240×240 IPS color display, plenty for emoji-style faces, and Adafruit publishes excellent Python libraries for it.

- [Adafruit Mini PiTFT 1.3" on Amazon](https://www.amazon.com/PiTFT-Display-240x240-Raspberry-ST7789/dp/B08F9XTKGK)

If you want something cheaper, generic ST7789 1.3" displays exist for ~$8 but they're bare boards — you'll be wiring 7 pins by hand. Not recommended for a first project.

### 4. Storage

**32GB microSD card (Class 10 / A1 rated)** — ~$8

Any reputable brand: SanDisk, Samsung, Kingston. Class 10 minimum for decent boot speed. 32GB is overkill for the OS + model, but smaller cards are barely cheaper.

- Search Amazon for "SanDisk Ultra 32GB microSD"

### 5. Power supply

**5V 2.5A micro-USB power supply** — ~$8

The Pi Zero 2 W uses **micro-USB** (not USB-C). Don't grab a phone charger and assume it'll work — you want a 2.5A supply for stability under load, and many phone chargers are 1A or 2A. The "official" Raspberry Pi one is reliable but third-party 2.5A micro-USB supplies work fine.

- Search Amazon for "Raspberry Pi Zero power supply 2.5A micro USB"

### 6. Wiring

**Female-to-female Dupont jumper cables** — ~$6

Needed to wire the INMP441 mic to the Pi's GPIO pins. You only need 6 connections, but cables come in big packs. If you bought the AITRIP mic 3-pack from above, **it includes cables and you can skip this**.

- Search Amazon for "Dupont jumper cables female to female"

---

## Optional but useful

### Case for the Pi

**Generic Pi Zero 2 W aluminum case with cutout for GPIO** — ~$10

You want a case that *doesn't* fully enclose the GPIO header, since the display HAT sits on top of it. Many cases for the Pi Zero are designed assuming nothing is plugged into the GPIO. Look for ones marketed as "GPIO-friendly" or "open-top."

For a v1 hobby build, a 3D-printed case from Thingiverse or a piece of foam-core works fine too.

### Heatsink

**Tiny aluminum heatsink** — ~$3

The Pi Zero 2 W gets warm under sustained load. A small heatsink stuck on the SoC keeps things stable. Often included in starter kits (see below).

### Just buy a starter kit

If you'd rather not assemble parts:

- [CanaKit Raspberry Pi Zero 2 W Basic Kit with Official Case](https://www.amazon.com/CanaKit-Raspberry-Zero-Basic-Official/dp/B0CT1Y3CQJ) — bundles Pi, case, power supply, microSD, HDMI/USB adapters

You'd still need to buy the mic and display separately. CanaKit is one of Raspberry Pi's authorized resellers, so quality is reliable.

---

## Wiring diagram (mic to Pi)

The INMP441 mic connects to the Pi's GPIO pins like this:

```
INMP441 pin    Pi GPIO pin (BCM)    Pi physical pin
─────────────────────────────────────────────────────
VDD       →    3.3V                 Pin 1
GND       →    GND                  Pin 6
SD        →    GPIO 20              Pin 38
SCK       →    GPIO 18              Pin 12
WS        →    GPIO 19              Pin 35
L/R       →    GND                  Pin 9
```

The display HAT sits on top of the GPIO header and uses different pins (SPI on GPIO 8, 9, 10, 11, 24, 25). The mic and display can coexist on the GPIO header without conflict.

Pi physical pin numbering reference: [pinout.xyz](https://pinout.xyz/)

---

## Total cost summary

| Item | Cost |
|---|---|
| Raspberry Pi Zero 2 WH | $22 |
| INMP441 microphone (3-pack with cables) | $8 |
| Adafruit Mini PiTFT 1.3" display | $18 |
| 32GB microSD card | $8 |
| 5V 2.5A micro-USB power supply | $8 |
| Case (optional) | $10 |
| **Total** | **~$74** |

If you skip the case and use what you have around for power: **~$56**.

---

## Things you probably already have

Not on the shopping list because almost everyone has them:

- **A computer** to flash the microSD card (any laptop works)
- **A microSD card reader** — built into many laptops; otherwise a $5 USB adapter
- **A monitor + USB keyboard** for initial Pi setup, OR a willingness to set up the Pi headless over Wi-Fi (slightly more involved but no extra hardware)

For headless setup you'll also need:
- A mini-HDMI to HDMI adapter (only if you want to plug the Pi into a monitor at some point) — ~$5
- A micro-USB to USB-A adapter (only if you want to plug in a USB keyboard) — ~$5

Both of these often come in starter kits.
