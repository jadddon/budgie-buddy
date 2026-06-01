---
name: Budgie Buddy Pi-side setup gotchas
description: Pi runtime decisions for Budgie Buddy — TFLite/audio/display gotchas that took hours to find
type: project
originSessionId: 16085007-28f6-4569-a6a7-78d4110b7e09
---
Five non-obvious decisions baked into the Pi-side stack for Budgie Buddy. These are durable — re-deriving them costs hours.

**1. Use `ai-edge-litert`, not `tflite-runtime`.**
Pi OS Trixie ships Python 3.13. No `tflite-runtime` aarch64 wheels for Python 3.13 on PyPI. `ai-edge-litert 2.1.4+` has a `cp313 manylinux_2_27_aarch64` wheel and is drop-in: `from ai_edge_litert.interpreter import Interpreter`.
**How to apply:** Install `ai-edge-litert` in `~/budgie_env`. TFLite API otherwise identical.

**2. Capture audio at 48kHz native, resample to 16kHz with scipy.**
INMP441 + googlevoicehat overlay only supports 48kHz. PortAudio bypasses ALSA's `plug` layer; requesting 16kHz raises `PaErrorCode -9997 Invalid sample rate`.
**How to apply:** `sd.InputStream(samplerate=48000, channels=2, dtype='int16')`, take channel 0 (channel 1 silent — L/R to GND), `/32768` to float32, `scipy.signal.resample_poly(audio, up=1, down=3)` → 16kHz. `scipy` is a hard dep on the Pi.

**3. Run TFLite/YAMNet in a subprocess, NOT in the main process.**
Loading TFLite (even single-threaded, with XNNPACK disabled via `OpResolverType.BUILTIN_WITHOUT_DEFAULT_DELEGATES`) in the same process as the SPI display corrupts display writes. Verified empirically 2026-05-14: a process that just imports the model + does no inference still produces partial/garbled face renders on the next display write. Memory layout / SIMD bandwidth contention with the Pi Zero 2 W's limited bus.
**How to apply:** `inference_worker.py` is a child process that loads TFLite + classifier and serves predictions over stdin/stdout pipes. Main process (display + audio) stays TFLite-free. ~5ms IPC overhead per inference, dwarfed by 350ms inference itself.

**4. DO NOT use `luma.lcd` — it kills I2S audio capture.**
luma.lcd uses RPi.GPIO for the display's DC/RST pins. RPi.GPIO's `setup()` call (and possibly its global GPIO mode init) disturbs the I2S audio driver on Pi OS Trixie. Verified empirically 2026-05-14: a single luma display write drops mic RMS from ~1900 to ~0.7 (silent). Only a Pi reboot recovers the mic. The "RuntimeWarning: This channel is already in use" warning from luma is the visible symptom.
**How to apply:** Use direct `spidev` (SPI) + `lgpio` (libgpiod, kernel-friendly) for the ST7789 driver. `lgpio` ships system-wide on Pi OS Trixie at `/usr/lib/python3/dist-packages/{lgpio.py, _lgpio.cpython-313-aarch64-linux-gnu.so}` — symlink both into the venv (`pip install lgpio` fails to build).

**5. DO NOT use `adafruit_rgb_display` (the `adafruit-circuitpython-rgb-display` lib).**
It chunks SPI pixel writes into 4KB pieces with Python-level GPIO toggles between chunks. Under any concurrent load (TFLite, audio, etc.) chunks get corrupted, producing partial bitmap renders. Visible especially with complex content (faces); solid colors hide the bug because a "lost chunk" preserves the same color.
**How to apply:** Same as #4 — direct spidev + lgpio ST7789 driver, ~80 lines, full single-transfer pixel writes.
