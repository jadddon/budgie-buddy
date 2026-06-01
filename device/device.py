"""Budgie Buddy live inference loop (Pi-side daemon).

Captures from the I2S mic at 48kHz, decimates to 16kHz with scipy, runs
YAMNet TFLite + the linear classifier every second over a rolling 3-second
window, applies the strict active-class override + alert detection, and
pushes state changes to the configured display backend.

Designed to run as a systemd service. Production config:
    --display st7789 --rotation 0 --quiet

Useful debugging invocations:
    python device.py --display console --verbose
    python device.py --dry-run                 # init everything, exit 0
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly

from inference import (
    HOP_S, WINDOW_S, WINDOW_SAMPLES, TARGET_RATE,
    QUIET, Pipeline, StateMachine, is_active,
)
from display import make_display, BroadcastingDisplay

NATIVE_RATE = 48000
DECIMATE = NATIVE_RATE // TARGET_RATE  # 3
HOP_SAMPLES_NATIVE = int(NATIVE_RATE * HOP_S)

HOME = Path.home()
DEFAULT_YAMNET = HOME / "yamnet.tflite"
DEFAULT_CLASSIFIER = HOME / "classifier.npz"
DEFAULT_FACES = HOME / "faces"

log = logging.getLogger("budgie")


def find_voicehat_index() -> int:
    for i, d in enumerate(sd.query_devices()):
        name = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in name or "googlevoi" in name):
            return i
    raise RuntimeError("voicehat input device not found in sd.query_devices()")


class RollingMic:
    """3-second 16kHz mono float32 ring buffer fed by a 48kHz stereo callback."""

    def __init__(self, device_index: int):
        self.buffer = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
        self.lock = threading.Lock()
        self._last_status_log = 0.0
        self._status_count = 0
        self._device_index = device_index
        self.stream = sd.InputStream(
            samplerate=NATIVE_RATE,
            channels=2,
            dtype="int16",
            blocksize=HOP_SAMPLES_NATIVE,
            device=device_index,
            callback=self._callback,
        )

    def _callback(self, indata, frames, time_info, status):
        if status:
            # Don't spam the log for routine xruns — coalesce.
            self._status_count += 1
            now = time.monotonic()
            if now - self._last_status_log > 60:
                log.warning("audio xrun ×%d in last interval (latest: %s)",
                            self._status_count, status)
                self._last_status_log = now
                self._status_count = 0
        try:
            mono_native = indata[:, 0].astype(np.float32) / 32768.0
            mono_16k = resample_poly(mono_native, 1, DECIMATE).astype(np.float32)
            with self.lock:
                n = len(mono_16k)
                if n >= WINDOW_SAMPLES:
                    self.buffer = mono_16k[-WINDOW_SAMPLES:].copy()
                else:
                    self.buffer = np.concatenate([self.buffer[n:], mono_16k])
        except Exception:
            log.exception("audio callback error (continuing)")

    def snapshot(self) -> np.ndarray:
        with self.lock:
            return self.buffer.copy()

    def start(self) -> None:
        self.stream.start()

    def pause(self) -> None:
        """Fully close the I2S stream, releasing the ALSA device. stop() alone
        leaves the I2S bit clock spinning, which electrically couples noise
        onto the SPI lines on this jumper-wire setup. close() is required
        to spin I2S down completely."""
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:
            log.exception("error closing mic stream")

    def resume(self) -> None:
        """Recreate the InputStream from scratch (close() destroyed it).
        ~50-100ms for ALSA to fully release + reopen the device."""
        try:
            self.stream = sd.InputStream(
                samplerate=NATIVE_RATE,
                channels=2,
                dtype="int16",
                blocksize=HOP_SAMPLES_NATIVE,
                device=self._device_index,
                callback=self._callback,
            )
            self.stream.start()
        except Exception:
            log.exception("error reopening mic stream")

    def stop(self) -> None:
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:
            log.exception("error stopping mic stream")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Budgie Buddy live classifier")
    p.add_argument("--display", choices=["st7789", "console"], default="st7789",
                   help="display backend (default: st7789)")
    p.add_argument("--rotation", type=int, choices=[0, 90, 180, 270], default=0,
                   help="display rotation in degrees")
    p.add_argument("--faces", type=Path, default=DEFAULT_FACES,
                   help="directory of face PNGs")
    p.add_argument("--yamnet", type=Path, default=DEFAULT_YAMNET,
                   help="path to yamnet.tflite")
    p.add_argument("--classifier", type=Path, default=DEFAULT_CLASSIFIER,
                   help="path to classifier.npz")
    p.add_argument("--verbose", "-v", action="store_true",
                   help="log per-window prediction details")
    p.add_argument("--dry-run", action="store_true",
                   help="initialize everything (model, mic, display) and exit 0")
    p.add_argument("--mirror-to", metavar="HOST[:PORT]", default=None,
                   help="broadcast state changes via UDP for a Mac-side viewer "
                        "(e.g. 192.168.1.42 or 255.255.255.255). Default port 5005.")
    return p.parse_args()


def _parse_mirror_target(spec: str) -> tuple[str, int]:
    """Parse 'host' or 'host:port' into (host, port). Default port 5005."""
    if ":" in spec:
        host, _, port = spec.rpartition(":")
        return host, int(port)
    return spec, 5005


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    log.info("loading classifier from %s", args.classifier)
    log.info("loading YAMNet from %s", args.yamnet)
    pipeline = Pipeline(args.yamnet, args.classifier)
    pipeline.warmup()
    log.info("pipeline warmed up. classes=%s vad_threshold=%.6f",
             pipeline.classes, pipeline.vad_threshold)

    mic_idx = find_voicehat_index()
    log.info("opening mic device index %d", mic_idx)
    mic = RollingMic(mic_idx)

    state_machine = StateMachine(
        classes=pipeline.classes,
        thresholds=None,
    )

    stop_flag = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop_flag.set())
    signal.signal(signal.SIGTERM, lambda *_: stop_flag.set())

    # Start mic BEFORE initializing the display. Empirically, opening the
    # PortAudio InputStream after display init puts the ST7789 into a state
    # where subsequent SPI writes silently no-op. Reversing the order gets
    # the display chip into a known-good state with audio already running.
    mic.start()
    log.info("mic stream started")

    # Brief settle so the audio backend is fully steady before we touch SPI
    time.sleep(0.5)

    log.info("initializing %s display (rotation=%d) from %s",
             args.display, args.rotation, args.faces)
    display = make_display(args.display, faces_dir=args.faces, rotation=args.rotation)

    if args.mirror_to:
        host, port = _parse_mirror_target(args.mirror_to)
        log.info("mirroring state changes via UDP to %s:%d", host, port)
        display = BroadcastingDisplay(display, host=host, port=port)

    if args.dry_run:
        log.info("dry run complete — everything initialized, exiting cleanly")
        display.close()
        mic.stop()
        return 0

    # Boot indicator: flash ALERT (bright yellow) so the user can tell the
    # screen is alive even if it immediately settles into the dim QUIET
    # face. Pause I2S DMA around each write so it can't disturb the SPI
    # controller mid-frame.
    mic.pause()
    time.sleep(1.0)
    display.show("alert")
    time.sleep(1.5)
    mic.resume()
    time.sleep(1.5)
    current_displayed = QUIET
    mic.pause()
    time.sleep(1.0)
    display.show(current_displayed)
    time.sleep(1.5)
    mic.resume()
    log.info("entering main loop")

    # Wait one window before first inference to let the buffer fill.
    stop_flag.wait(timeout=WINDOW_S)

    consecutive_inference_failures = 0

    try:
        while not stop_flag.is_set():
            window = mic.snapshot()

            try:
                if not is_active(window, pipeline.vad_threshold):
                    raw_pred, probs = QUIET, None
                else:
                    t0 = time.perf_counter()
                    raw_pred, probs = pipeline.predict(window)
                    infer_ms = (time.perf_counter() - t0) * 1000
                    # Full per-class probs so we can see when angry was even
                    # in the running. Order matches pipeline.classes:
                    #   ['angry', 'beak-grind', 'chatter', 'contact-call']
                    log.debug("predict raw=%s ang=%.2f grd=%.2f cht=%.2f cal=%.2f infer=%.0fms",
                              raw_pred,
                              float(probs[0]), float(probs[1]),
                              float(probs[2]), float(probs[3]),
                              infer_ms)
                consecutive_inference_failures = 0
            except Exception:
                consecutive_inference_failures += 1
                log.exception("inference error #%d (continuing)",
                              consecutive_inference_failures)
                if consecutive_inference_failures >= 5:
                    log.error("5 consecutive inference failures — bailing")
                    return 2
                stop_flag.wait(timeout=HOP_S)
                continue

            displayed = state_machine.update(raw_pred, probs, time.time())

            if displayed != current_displayed:
                try:
                    # FULLY close I2S, wait 1s for bit clock spin-down,
                    # send UDP to display server, wait 1.5s tail so the
                    # SPI write (running in display_server process) has
                    # plenty of time to finish before audio resumes. ~3.5s
                    # total audio gap per state change.
                    mic.pause()
                    time.sleep(1.0)
                    t0 = time.perf_counter()
                    display.show(displayed)
                    time.sleep(1.5)
                    show_ms = (time.perf_counter() - t0) * 1000
                    mic.resume()
                    current_displayed = displayed
                    log.info("state -> %s  (sent UDP %.0fms +1.5s tail)", displayed, show_ms)
                except Exception:
                    log.exception("display.show(%s) failed (continuing)", displayed)
                    try:
                        mic.resume()
                    except Exception:
                        pass

            stop_flag.wait(timeout=HOP_S)
    finally:
        log.info("shutting down")
        mic.stop()
        display.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
