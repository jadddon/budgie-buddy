---
name: budgie-buddy-pi-setup
description: Budgie Buddy Pi runtime gotchas — TFLite/audio/display/SPI quirks that took hours to find
metadata: 
  node_type: memory
  type: project
  originSessionId: 3652d0df-6945-478d-9cfc-c295e26717e8
---

Six non-obvious Pi-side decisions baked into Budgie Buddy. Re-deriving costs hours. Updated 2026-05-31 with the full audio↔SPI contention fix.

**1. Use `ai-edge-litert`, not `tflite-runtime`.**
Pi OS Trixie ships Python 3.13. No `tflite-runtime` aarch64 wheels for 3.13 on PyPI. `ai-edge-litert 2.1.4+` has a cp313 manylinux wheel and is drop-in: `from ai_edge_litert.interpreter import Interpreter`.
**How to apply:** Install `ai-edge-litert` in `~/budgie_env`. API otherwise identical.

**2. Capture audio at 48kHz native, resample to 16kHz with scipy.**
INMP441 + googlevoicehat overlay only supports 48kHz. PortAudio bypasses ALSA's `plug` layer; requesting 16kHz raises `PaErrorCode -9997 Invalid sample rate`.
**How to apply:** `sd.InputStream(samplerate=48000, channels=2, dtype='int16')`, take channel 0, `/32768` to float32, `scipy.signal.resample_poly(audio, up=1, down=3)` → 16kHz.

**3. Run TFLite in a subprocess, NOT in the main process.**
Loading TFLite into the same process as the SPI display corrupts display writes. Even just *importing* the model with no inference triggered partial renders. Memory-layout / SIMD contention with the Pi Zero 2 W's limited bus.
**How to apply:** `inference_worker.py` is a child process serving predictions over stdin/stdout pipes. ~5ms IPC, dwarfed by 350ms inference.

**4. DO NOT use `luma.lcd` — it kills I2S audio AND produces partial renders.**
luma uses RPi.GPIO; its `setup()` disturbs the I2S driver (mic returns silent until reboot). And on the Waveshare 2" ST7789VW it only renders ~1/5 of the panel. Both confirmed empirically 2026-05-14 + 2026-05-31.
**How to apply:** Direct `spidev` (SPI) + `lgpio` (libgpiod) ST7789 driver in `device/display.py`. `lgpio` ships at `/usr/lib/python3/dist-packages/`; symlink into venv (`pip install lgpio` fails to build).

**5. DO NOT use `adafruit_rgb_display`.**
Chunks SPI pixel writes into 4KB pieces with Python-level GPIO toggles between chunks. Under any concurrent load, chunks get corrupted → partial bitmap renders. Solid colors hide the bug.
**How to apply:** Same as #4 — direct spidev + lgpio.

**6. Audio I2S contends with SPI fundamentally — even pause/resume in the same process isn't enough.**
Solved 2026-05-31 the hard way after ~3 hours of failed in-process workarounds. Symptoms when audio + SPI are in the same Python process: "white/gray flickering," "top half OK, bottom half horizontal lines," "static then black," "green blocks with lines." Even `stream.stop()+close()` + multi-second drain + reopen STILL corrupts SPI writes — once a Python process has opened `sounddevice.InputStream`, something in PortAudio/ALSA leaves state that poisons subsequent SPI ioctls in that process FOREVER.

**The fix: separate processes.**
  - `device/display_server.py` owns SPI exclusively, listens on local UDP (127.0.0.1:5006), calls `ST7789Display.show(state)` on each packet. NEVER imports sounddevice.
  - `device.py` runs `--display console --mirror-to 127.0.0.1:5006`. It opens audio + does inference, broadcasts state changes via UDP, never touches SPI.
  - Around each UDP send: `mic.pause()` (stream.stop+close), 1.0s drain, send UDP, 1.5s tail, `mic.resume()` (recreate InputStream). The pause ensures I2S clock is fully spun down before display_server's SPI write fires.
  - Required prereqs from before: `spidev.bufsiz=262144` in cmdline.txt, atomic single `writebytes2`, 8MHz SPI baudrate.

**Why same-process pause didn't work:** Hypothesis is that once sounddevice has been imported and a stream opened, some PortAudio / ALSA / Pi DMA state lingers in that process address space and corrupts every subsequent SPI transfer the process makes — regardless of whether the audio stream is currently active. Process boundary is the only reliable isolation.

**How to apply:** Run BOTH processes for the device to function visually. Systemd should have two units: `budgie-display.service` (display_server) and `budgie-buddy.service` (device.py).
  - `budgie-display.service`: `After=network.target`, `WantedBy=multi-user.target`. **Do NOT use `After=multi-user.target`** — that creates a silent dep deadlock with WantedBy and the service never starts on boot (Result=success, ActiveState=inactive, no journal entries — totally invisible failure).
  - `budgie-buddy.service`: `After=network.target sound.target budgie-display.service`, `Wants=budgie-display.service` (NOT `Requires=` — strict requires also silently skip on cold boot when display.service is still in its ExecStartPre).

Total audio gap per state change is ~3.5 sec (1s drain + 154ms SPI + 1.5s tail) which is invisible to the 1-sec inference hop and the bird.
