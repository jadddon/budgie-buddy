"""Inference pipeline + state machine for Budgie Buddy.

Two reusable pieces, used by both the live device loop (`device.py`) and the
offline replay test (`device_offline.py`):

  - `Pipeline.predict(window_16k)` runs YAMNet TFLite + the linear classifier
    on a single 3-sec 16kHz mono window and returns (top_class, probs).
  - `StateMachine.update(raw_pred, probs, now)` applies 5-window EMA
    smoothing, the strict active-class override rule, and alert detection,
    returning the *displayed* state.

Keeping these decoupled from audio capture and display lets us replay
prerecorded WAVs deterministically and reproduce display behavior end-to-end
without any hardware.
"""

from __future__ import annotations

import subprocess
import sys
from collections import deque
from pathlib import Path

import numpy as np

WORKER_PATH_CANDIDATES = [
    Path(__file__).parent / "inference_worker.py",
    Path.home() / "inference_worker.py",
]
READY_MARKER = b"\xff\xff\xff\xff"

# ---------- Audio constants ----------
TARGET_RATE = 16000
WINDOW_S = 3.0
HOP_S = 1.0
WINDOW_SAMPLES = int(TARGET_RATE * WINDOW_S)

# ---------- State machine constants ----------
SMOOTHING_N = 3
ALERT_WINDOW_N = 10
ALERT_PERSIST_S = 5.0

# Hybrid raw-override: when N consecutive raw predictions agree on an active
# class at very high confidence, bypass smoothing and show that state
# immediately. Catches short emotional bursts (4-second angry outbursts) that
# the EMA would otherwise smooth into invisibility.
RAW_OVERRIDE_N = 1
RAW_OVERRIDE_CONF = 0.90

# Active-class priority order: when multiple cross threshold in the same
# window, the EARLIER entry in this list wins. Angry first (always overrides
# the rest), then contact-call (overrides chatter/beak-grind), then chatter.
# See project memory budgie_buddy_state_rules.
ACTIVE_PRIORITY = ("angry", "contact-call", "chatter")
ACTIVE_CLASSES = frozenset(ACTIVE_PRIORITY)

# After ANY angry detection, keep the angry face shown for this long even if
# subsequent windows don't classify as angry. Angry events are usually brief
# and we want the face to register visually before reverting.
ANGRY_PERSIST_S = 6.0

QUIET = "quiet"
ANGRY = "angry"
ALERT = "alert"

DEFAULT_THRESHOLDS = {
    "angry": 0.40,          # very sensitive — angry should win whenever it appears at all
    "beak-grind": 0.65,
    "chatter": 0.65,        # raised slightly so chatter doesn't preempt borderline angry
    "contact-call": 0.65,
}


def softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max()
    e = np.exp(x)
    return e / e.sum()


def is_active(window_16k: np.ndarray, vad_threshold: float) -> bool:
    """At least 30% of 30ms frames must exceed RMS threshold."""
    frame_len = int(TARGET_RATE * 0.030)
    n_frames = len(window_16k) // frame_len
    if n_frames == 0:
        return False
    framed = window_16k[: n_frames * frame_len].reshape(n_frames, frame_len)
    rms = np.sqrt((framed ** 2).mean(axis=1))
    return (rms > vad_threshold).mean() >= 0.30


class Pipeline:
    """YAMNet TFLite + linear classifier, run in a subprocess.

    Why subprocess: TFLite (even single-threaded, no XNNPACK) loaded into
    a Python process empirically corrupts SPI writes on the Pi Zero 2 W,
    producing partial display renders. Isolating it in a child process
    keeps the parent's address space TFLite-free and the display works.
    The IPC overhead is a few ms per inference — negligible vs. the ~350ms
    inference itself.

    Wire protocol over stdin/stdout (binary):
      - On startup, child writes READY_MARKER (4 bytes) when models loaded
      - For each prediction:
          parent writes 192000 bytes (48000 float32 audio samples)
          child writes 16 bytes (4 float32 probabilities)
    Stderr is left available for log lines from the worker.
    """

    def __init__(self, yamnet_path: Path, classifier_path: Path):
        # Load classifier metadata in the parent (small, no TFLite needed)
        data = np.load(classifier_path, allow_pickle=True)
        self.classes = [str(c) for c in data["classes"]]
        self.vad_threshold = float(data["vad_threshold"])

        worker = next((p for p in WORKER_PATH_CANDIDATES if p.exists()), None)
        if worker is None:
            raise FileNotFoundError(
                f"inference_worker.py not found in {WORKER_PATH_CANDIDATES}"
            )

        self._proc = subprocess.Popen(
            [sys.executable, str(worker), str(yamnet_path), str(classifier_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,  # inherit — log lines visible in parent's terminal
            bufsize=0,
        )

        # Wait for worker to signal it's ready (model loaded)
        ready = self._read_exact(len(READY_MARKER))
        if ready != READY_MARKER:
            raise RuntimeError(f"worker didn't signal ready: got {ready!r}")

    def _read_exact(self, n: int) -> bytes:
        """Read exactly n bytes from the worker's stdout, or raise if it dies."""
        out = bytearray()
        while len(out) < n:
            chunk = self._proc.stdout.read(n - len(out))
            if not chunk:
                rc = self._proc.poll()
                raise RuntimeError(
                    f"inference worker died (returncode={rc}) "
                    f"after {len(out)}/{n} bytes"
                )
            out.extend(chunk)
        return bytes(out)

    def warmup(self) -> None:
        """One throwaway inference so the first real predict isn't slow."""
        self.predict(np.zeros(WINDOW_SAMPLES, dtype=np.float32))

    def predict(self, window_16k: np.ndarray) -> tuple[str, np.ndarray]:
        """Returns (top_class_name, raw_probs). Round-trips via subprocess."""
        self._proc.stdin.write(window_16k.astype(np.float32).tobytes())
        self._proc.stdin.flush()
        result = self._read_exact(16)
        probs = np.frombuffer(result, dtype=np.float32)
        return self.classes[int(np.argmax(probs))], probs

    def close(self) -> None:
        if self._proc.poll() is None:
            try:
                self._proc.stdin.close()
            except Exception:
                pass
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._proc.kill()


class StateMachine:
    """Smoothing + strict active-class override + alert detection.

    `update(prediction, probs, now)` is called once per hop. `prediction` is
    the raw top class from `Pipeline.predict`, or `QUIET` if VAD said silent
    (in which case `probs` may be `None`). `now` is a monotonic-ish
    timestamp used for alert persistence; pass `time.time()` live or a
    synthetic offset when replaying.
    """

    def __init__(
        self,
        classes: list[str],
        thresholds: dict[str, float] | None = None,
        smoothing_n: int = SMOOTHING_N,
        alert_window_n: int = ALERT_WINDOW_N,
        alert_persist_s: float = ALERT_PERSIST_S,
        raw_override_n: int = RAW_OVERRIDE_N,
        raw_override_conf: float = RAW_OVERRIDE_CONF,
    ):
        self.classes = classes
        self.thresholds = thresholds or DEFAULT_THRESHOLDS
        self.recent_probs: deque[np.ndarray] = deque(maxlen=smoothing_n)
        self.recent_predictions: deque[str] = deque(maxlen=alert_window_n)
        self.recent_raw: deque[tuple[str, float]] = deque(maxlen=raw_override_n)
        self.raw_override_n = raw_override_n
        self.raw_override_conf = raw_override_conf
        self.alert_persist_s = alert_persist_s
        self.angry_persist_s = ANGRY_PERSIST_S
        self.last_alert_time = -1e9
        self.last_angry_time = -1e9
        self.last_state_chosen: str = QUIET
        self.last_smoothed: np.ndarray | None = None

    def _raw_override(self) -> str | None:
        """Return active class if last N raw predictions agree at high conf."""
        if len(self.recent_raw) < self.raw_override_n:
            return None
        items = list(self.recent_raw)
        first_class = items[0][0]
        if first_class not in ACTIVE_CLASSES:
            return None
        if any(c != first_class for c, _ in items):
            return None
        if any(conf < self.raw_override_conf for _, conf in items):
            return None
        return first_class

    def _strict_pick(self, smoothed: np.ndarray) -> str:
        by_class = dict(zip(self.classes, smoothed.tolist()))
        # Walk ACTIVE_PRIORITY in order — first class that's above its
        # own threshold wins (regardless of relative probability).
        for cls in ACTIVE_PRIORITY:
            if cls in by_class and by_class[cls] >= self.thresholds[cls]:
                return cls
        # No active class qualifies — fall through to top overall (lets
        # beak-grind show when it's the highest-confidence class).
        top = max(by_class.items(), key=lambda cp: cp[1])
        if top[1] >= self.thresholds[top[0]]:
            return top[0]
        return QUIET

    def update(
        self,
        raw_prediction: str,
        probs: np.ndarray | None,
        now: float,
    ) -> str:
        if probs is not None:
            self.recent_probs.append(probs)
            top_conf = float(probs.max())
            self.recent_raw.append((raw_prediction, top_conf))

            override = self._raw_override()
            if override is not None:
                chosen = override
                # Skip computing smoothed (still record into recent_probs above
                # so that EMA is correctly populated for non-override windows).
                self.last_smoothed = np.mean(np.stack(list(self.recent_probs)), axis=0)
            else:
                self.last_smoothed = np.mean(np.stack(list(self.recent_probs)), axis=0)
                chosen = self._strict_pick(self.last_smoothed)
        else:
            # Silent window — don't add to recent_probs (let smoothing decay
            # naturally as new vocal windows come in). Also clear the raw
            # override deque so we don't bridge across silence gaps.
            self.recent_raw.clear()
            chosen = QUIET

        self.recent_predictions.append(chosen)

        # Track when angry was actually detected so it can stick on-screen
        # for ANGRY_PERSIST_S even if subsequent windows go quiet/beak-grind.
        if chosen == ANGRY:
            self.last_angry_time = now

        seen = set(self.recent_predictions)
        if "chatter" in seen and "angry" in seen:
            self.last_alert_time = now

        # Display priority (highest first):
        #   alert  (chatter + angry recently → distress + happy combo)
        #   angry  (sticky — bird was angry recently)
        #   chosen (the just-computed state from this window)
        if now - self.last_alert_time < self.alert_persist_s:
            displayed = ALERT
        elif now - self.last_angry_time < self.angry_persist_s:
            displayed = ANGRY
        else:
            displayed = chosen

        self.last_state_chosen = displayed
        return displayed
