# Pi bring-up checklist

Run this when the ST7789 display is wired and you want to bring the device up. Each step is independently verifiable — a failure tells you exactly where you are.

## Prereqs

- SSH key auth from this Mac to `jadddon@budgie.local`
- `/boot/firmware/config.txt` has `dtparam=i2s=on` + `dtoverlay=googlevoicehat-soundcard` (done)
- SPI enabled (Step 1 below if not yet)
- Pi venv at `~/budgie_env` with: `ai-edge-litert`, `numpy`, `scipy`, `sounddevice`, `Pillow`, `spidev`, `lgpio` (symlinked from `/usr/lib/python3/dist-packages/`)
- `~/yamnet.tflite` and `~/classifier.npz` on the Pi

**Critical reminders before you start:**
- Display library is **direct spidev + lgpio** — *do not* introduce `luma.lcd` (kills I2S audio) or `adafruit_rgb_display` (chunks SPI into 4KB, partial bitmap renders).
- TFLite runs in a subprocess (`inference_worker.py`). Don't move it back into the main process — corrupts SPI writes.
- All face PNGs are 320×240 landscape; rotation is handled by the chip's MADCTL, not PIL.

## 1. Enable SPI (one-time)

```bash
ssh -t jadddon@budgie.local "sudo raspi-config nonint do_spi 0 && sudo reboot"
ssh jadddon@budgie.local "lsmod | grep spi_ && ls /dev/spi*"
# expect: spi_bcm2835 loaded, /dev/spidev0.0 + /dev/spidev0.1 present
```

## 2. Wire the display per the spec

See `BUDGIE_BUDDY_CONTEXT.md` "Display (to wire when it arrives)". **Critical:** BL → Pin 17 (3.3V always-on), NOT Pin 12 (would break I2S clock).

## 3. Deploy latest code + faces

```bash
./device/deploy.sh
```

## 4. Display sanity check (no audio, no inference)

```bash
ssh jadddon@budgie.local "~/budgie_env/bin/python ~/display_test.py"
```

Red square + "HELLO BUDGIE" → SPI/wiring/Pillow all working. (Note: this uses the older Adafruit lib just for a known-good visual check — *not* what production uses.)

## 5. The critical audio-survives-display test

This is the test that caught the luma/RPi.GPIO bug. Run it before trusting anything:

```bash
# reboot first to ensure clean kernel state
ssh -t jadddon@budgie.local "sudo reboot"
sleep 25
# audio works at boot?
ssh jadddon@budgie.local "~/budgie_env/bin/python ~/audio_smoke.py" | tail -3
# expect: rms ~0.05 (or higher if room is noisy)
# now run device.py for a few seconds, Ctrl-C, then test audio again
ssh -t jadddon@budgie.local "timeout 8 ~/budgie_env/bin/python ~/device.py --display st7789 --rotation 180"
ssh jadddon@budgie.local "~/budgie_env/bin/python ~/audio_smoke.py" | tail -3
# expect: rms still ~0.05. If rms drops to ~0.0 → display lib regressed to killing I2S
```

## 6. Cycle through all 6 face PNGs (visual rotation check)

```bash
ssh -t jadddon@budgie.local "cd ~ && ~/budgie_env/bin/python -c '
from pathlib import Path; import time
from display import ST7789Display, STATES
d = ST7789Display(Path.home() / \"faces\", rotation=180)
for s in STATES: d.show(s); time.sleep(2)
'"
```

If faces are upright + correctly oriented → rotation=180 is right. Otherwise try 0/90/270.

## 7. Dry-run device.py

```bash
ssh jadddon@budgie.local "~/budgie_env/bin/python ~/device.py --dry-run --display st7789 --rotation 180"
# expect: 'dry run complete' message
```

## 8. Run interactively to confirm it reacts

Use `ssh -t` so Ctrl-C propagates cleanly:

```bash
ssh -t jadddon@budgie.local "~/budgie_env/bin/python ~/device.py --display st7789 --rotation 180 --verbose"
```

Play `bird_test.wav` from your laptop speaker near the mic. Within 1-2s, screen should change colors per state (red=angry, purple=beak-grind, etc.). Per-window debug lines stream to stdout. Ctrl-C to stop.

## 9. Install + start systemd service

```bash
./device/deploy.sh --install --restart
ssh jadddon@budgie.local "sudo journalctl -u budgie-buddy.service -f"
```

## 10. Reboot to verify autostart

```bash
ssh -t jadddon@budgie.local "sudo reboot"
sleep 60
ssh jadddon@budgie.local "sudo systemctl status budgie-buddy.service --no-pager | head -10"
# expect: active (running), screen showing QUIET
```

## Recovery cheatsheet

| Symptom | Likely cause | Fix |
|---|---|---|
| Display is black | BL not on Pin 17, or SPI not enabled | check pin 17 wiring; `lsmod \| grep spi_bcm2835` |
| Display garbled / partial | Reverted to adafruit lib or luma | check display.py is using direct spidev + lgpio |
| Mic stops capturing (rms drops to ~0) | Display lib regressed to `luma.lcd` (RPi.GPIO) | revert to spidev+lgpio direct driver; reboot Pi to recover mic |
| `Invalid sample rate` from sounddevice | Audio path bug | confirm device.py uses 48000 native + scipy resample |
| `voicehat input device not found` | Stale Python process holding mic | `ps -ef \| grep python`, kill; or reboot |
| State changes never happen | VAD silent always — audio not loud enough, or stale device.py holding mic | run `vad_monitor.py` while playing audio; check for stale processes |
| Subprocess hangs | inference_worker.py crashed | check stderr of `inference_worker` in journalctl |
| Wrong face orientation | physical mount different than rendered | adjust `--rotation` arg (try 0/90/180/270) in systemd unit |
| Service crash-looping | `sudo journalctl -u budgie-buddy.service -n 100` | most failures show the root cause in the last 100 lines |

## Why each library choice (durable knowledge)

- **`ai-edge-litert`** not `tflite-runtime`: no PyPI wheels for Python 3.13 on aarch64.
- **subprocess inference**: TFLite in main process → corrupts SPI display writes. Isolation via child process keeps parent TFLite-free.
- **spidev + lgpio direct driver**: `luma.lcd` uses RPi.GPIO which collides with the I2S audio driver (mic dies after first display write); `adafruit_rgb_display` chunks SPI in 4KB pieces causing partial renders under any concurrent load. lgpio uses libgpiod (kernel-friendly).
- **48kHz native capture + scipy resample**: PortAudio bypasses ALSA's `plug` layer; the I2S mic only supports its native 48kHz rate.
- **Text-on-color face PNGs** (not bitmap emoji): partial renders from any future SPI hiccup are still readable as a colored background; emoji bitmaps would be glitched.
