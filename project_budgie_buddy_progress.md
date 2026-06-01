---
name: Budgie Buddy build progress (paused 2026-05-14)
description: Where the Budgie Buddy device-side build was paused — what works, what's next
type: project
originSessionId: 16085007-28f6-4569-a6a7-78d4110b7e09
---
Build paused 2026-05-14 mid-display-driver-rewrite. Pi powered off.

**What works:**
- Phase 0/1 complete: TFLite/YAMNet parity, audio capture (48kHz→16kHz resample), inference loop, smoothing/state machine, alert detection.
- Display hardware (Waveshare 2" ST7789VW) wired and verified — `display_test.py` shows red square + text cleanly.
- Text-on-color face PNGs render at 320x240 (`render_faces.py` rewrites — solid color bg + big white/black state name centered).
- Subprocess inference (`inference_worker.py`) — TFLite isolated to a child process; `Pipeline` class IPC works.
- Strict active-class override + hybrid raw-override (2 consecutive ≥0.90 raw active-class predictions bypass EMA) + 3-window EMA smoothing — verified via offline replay against bird_test.wav.
- systemd unit + deploy.sh + PI_BRINGUP.md checklist all drafted.

**The hardware story (durable, see project_budgie_buddy_pi_setup memory):**
- TFLite in main process → corrupts SPI display writes → must run in subprocess.
- `luma.lcd` → uses RPi.GPIO → kills I2S audio capture (mic returns silent until Pi reboot). Confirmed 2026-05-14 with isolating test.
- `adafruit_rgb_display` → chunks SPI in 4KB pieces → partial bitmap renders.
- The working path: **direct spidev + lgpio ST7789 driver** (lgpio uses libgpiod, kernel-friendly).

**Where I left off:**
- About to write the direct ST7789 driver in `device/display.py` replacing the (broken) luma-based class.
- `lgpio` symlinked into the Pi's venv (`~/budgie_env/lib/python3.13/site-packages/lgpio.py` + `_lgpio.cpython-313-aarch64-linux-gnu.so`). `spidev` already pip-installed.
- Bitmap emoji faces deferred — we're shipping with text-on-color faces first ("CHATTER", "ANGRY", etc., big white/black text on color bg per state). Bitmap emoji can be revisited once core flow works.
- MADCTL rotation tentatively 0xA0 (landscape, Y flipped) to match user's preferred orientation (was luma rotate=2). May need adjustment.

**To resume (in order):**
1. SSH in (`ssh jadddon@budgie.local` — key auth set up). **Reboot the Pi first** to clear any stale audio kernel state.
2. Verify mic via `~/budgie_env/bin/python ~/audio_smoke.py` (rms should be > 0.001).
3. Write `ST7789Display` in `device/display.py` using spidev + lgpio. ST7789 init: SWRESET→sleep 150ms→SLPOUT→sleep 10ms→COLMOD(0x55=RGB565)→MADCTL→INVON→NORON→DISPON. Per-frame: CASET, RASET, RAMWR + RGB565 pixel bytes (big-endian).
4. Deploy via `device/deploy.sh`.
5. Test full sequence: reboot → audio_smoke (works) → device.py with text faces → audio_smoke after (still works). If both pass, install systemd and ship.

**Pi-side files in place at session end:**
- `~/yamnet.tflite`, `~/classifier.npz`, `~/bird_test.wav`
- `~/device.py`, `~/inference.py`, `~/inference_worker.py`, `~/display.py` (still luma-based, needs rewrite)
- `~/faces/*.png` (six 320x240 text-on-color)
- Helper tests: `~/audio_smoke.py`, `~/yamnet_smoke.py`, `~/vad_monitor.py`, `~/test_luma.py`, `~/test_rotation.py`, `~/contention_test.py`, `~/diagnose_*.py`, `~/test_tflite_vs_display.py`

**Mac-side canonical source: `~/Desktop/budgie_buddy/device/*`**
