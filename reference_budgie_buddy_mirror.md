---
name: budgie-buddy-mirror-viewer-pattern
description: "Mac-side pygame window that mirrors what the Pi's display *should* be showing — for diagnosing Pi display bugs"
metadata: 
  node_type: memory
  type: reference
  originSessionId: 3652d0df-6945-478d-9cfc-c295e26717e8
---

For Budgie Buddy display debugging: a pygame window on the Mac shows what the Pi's ST7789 *intends* to render, in real time. Compare side-by-side with the physical screen — any difference is a display hardware/driver issue, not a state-logic issue.

**Architecture:**
- `device/display.py` has a `BroadcastingDisplay` decorator that wraps any Display and fires a tiny UDP packet (`"<frame_num>:<state>"`) on each `show()` call.
- `device.py` accepts `--mirror-to HOST[:PORT]` (default port 5005); when set, wraps the chosen display.
- `tools/mirror_viewer.py` (Mac side) listens on UDP, loads the same `device/faces/*.png` PNGs, and renders the current state in a pygame window with a status bar (last state, packet count, drops, time since last update).

**Why this caught the luma regression instantly:** Mac mirror showed full emoji, Pi panel showed ~1/5. Conclusion was immediate: state logic + face PNGs + state-change broadcasting all work; the bug is in the SPI write path (luma.lcd). Without the mirror we'd have spent an hour suspecting the wrong layer.

**How to apply:**
- On Mac: `tools/.venv/bin/python tools/mirror_viewer.py` (lightweight venv with just pygame+Pillow).
- On Pi: add `--mirror-to <mac-lan-ip>` to the device.py invocation. Mirror is fire-and-forget UDP, zero impact if Mac viewer isn't running.
- "STALE" indicator in the viewer's status bar means "Pi hasn't sent a state *change* lately" — not necessarily a crash. The broadcaster only fires on transitions, not every prediction.
- For viewing physical Pi display + Mac mirror together: keep the Pi's screen in view, mirror window on the laptop. Difference = SPI/driver bug; match = state-logic bug.
