---
name: budgie-buddy-build-progress
description: "Where the Budgie Buddy device-side build stands — what works, what's next"
metadata: 
  node_type: memory
  type: project
  originSessionId: 3652d0df-6945-478d-9cfc-c295e26717e8
---

Active again 2026-05-31. Project relocated from `~/Desktop/budgie_buddy/` to `~/budgie_buddy/` (Desktop was iCloud-synced → TCC blocked Claude Code; move sidestepped both).

**What works:**
- Phase 0/1 complete: TFLite/YAMNet parity, audio capture (48kHz→16kHz resample), inference loop, smoothing/state machine, alert detection.
- Display: Waveshare 2" ST7789VW rendering full color emoji faces via direct spidev+lgpio driver (see [[project_budgie_buddy_pi_setup]] for the durable hardware story). Replaces the broken luma.lcd impl on 2026-05-31 — luma rendered only ~1/5 of the panel.
- Color emoji face PNGs (~30-40KB each, Apple Color Emoji on solid color background) rendered via `device/render_faces.py`.
- Mac-side mirror viewer (`tools/mirror_viewer.py`) over UDP — see [[reference_budgie_buddy_mirror]].
- Subprocess inference (`inference_worker.py`) — TFLite isolated to a child process.
- Strict active-class override + 3-window EMA + alert detection — verified offline.

**Where things stand 2026-05-31 EOD:**
- Pi running `device.py --display st7789 --rotation 90 --mirror-to <mac-ip> --verbose` cleanly with **full color emoji rendering correctly even with audio active**.
- Audio↔SPI contention solved via 3-part fix (see [[project_budgie_buddy_pi_setup]] step 6): kernel `spidev.bufsiz=262144`, atomic single-`writebytes2` per frame, and `mic.pause()/resume()` around each `display.show()`. SPI baudrate 8MHz, ~154ms per atomic frame transfer.
- Inference thresholds tuned 2026-05-31 — final settings:
  - `DEFAULT_THRESHOLDS = {angry: 0.40, beak-grind: 0.65, chatter: 0.65, contact-call: 0.65}` (angry very sensitive)
  - `RAW_OVERRIDE_N = 1` (any single 0.90+ active-class prediction flips face immediately)
  - `ACTIVE_PRIORITY = ("angry", "contact-call", "chatter")` — strict order, angry beats everything else when above threshold (NOT highest-prob)
  - `ANGRY_PERSIST_S = 6.0` — angry face sticks 6s after detection so it actually registers visually
  - **Trade-off accepted:** more false-positive angry alerts vs. catching real angry budgie sounds. Project memory previously warned against low angry threshold for the gift recipient — if false positives become a problem, raise back to ~0.65.
- Mac mirror viewer working — see [[reference_budgie_buddy_mirror]]. Caught both the luma regression AND the audio↔SPI contention in minutes by comparing intended state vs physical screen.
- Main `~/budgie_buddy/.venv` has broken shebangs (still points at old Desktop path) — rebuild needed before next training run, not needed for device work.
- Tiny `~/budgie_buddy/tools/.venv` (pygame + Pillow only) for running the mirror viewer on Mac.

**Status 2026-05-31 EOD:**
- ✅ Two-process architecture deployed via systemd (`budgie-display.service` + `budgie-buddy.service`, see [[project_budgie_buddy_pi_setup]] step 6). Both `enabled`, autostart on boot. Verified post-reboot.
- ✅ Rotation=90 confirmed correct for plush mount.
- ⏳ Plush enclosure assembly — Phase 5 (hardware/mechanical, not code).
- ⏳ Optional v2 ideas: web UI for tuning thresholds, recording-this-bird training, longer rolling stats, USB mic + single-process simplification.

**Why:** This is a gift for a friend's new female budgie. Cute > impressive; fail to neutral (🤐) never to alarm (😡).

**How to apply:** When resuming, SSH to `jadddon@192.168.1.181` (or `budgie.local` if mDNS works), check `pgrep -af budgie_env` for stale processes, and use the mirror viewer side-by-side with the physical screen for any visual debugging.
