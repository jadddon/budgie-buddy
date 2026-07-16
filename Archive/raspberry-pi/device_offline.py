"""Offline replay test: simulate the device end-to-end on a WAV file.

Reads a WAV, slices it the way the live loop would, runs Pipeline +
StateMachine, and writes one PNG per second to `replay_frames/` showing
exactly what the display would have shown at that moment. Also prints a
timeline of state changes and assembles a contact-sheet for at-a-glance
inspection.

Use this to validate UI/state behavior whenever you change classification
logic, smoothing, thresholds, or face PNGs — no Pi, no mic, deterministic.

    python device/device_offline.py ../bird_test.wav

Outputs:
    device/replay_frames/             one PNG per tick
    device/replay_frames/contact.png  6-up grid of all unique frames
    stdout                            timeline of state changes
"""

from __future__ import annotations

import argparse
import wave
from pathlib import Path

import numpy as np
from PIL import Image

from inference import (
    HOP_S, WINDOW_SAMPLES, TARGET_RATE, QUIET,
    Pipeline, StateMachine, is_active,
)
from display import FileDisplay, STATES

DEVICE_DIR = Path(__file__).parent
PROJECT_DIR = DEVICE_DIR.parent
DEFAULT_YAMNET = PROJECT_DIR / "yamnet.tflite"          # may not exist on Mac
DEFAULT_CLASSIFIER = PROJECT_DIR / "models" / "classifier.npz"
DEFAULT_FACES = DEVICE_DIR / "faces"


def load_wav_mono_16k(path: Path) -> np.ndarray:
    """Native 16kHz mono WAV reader, no librosa dep. Errors loudly if mismatch."""
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        n_channels = w.getnchannels()
        sampwidth = w.getsampwidth()
        n_frames = w.getnframes()
        raw = w.readframes(n_frames)
    if sr != 16000:
        raise ValueError(f"expected 16kHz WAV, got {sr}Hz at {path}")
    if sampwidth != 2:
        raise ValueError(f"expected 16-bit PCM, got {sampwidth*8}-bit at {path}")
    audio = np.frombuffer(raw, dtype=np.int16)
    if n_channels > 1:
        audio = audio.reshape(-1, n_channels).mean(axis=1).astype(np.int16)
    return audio.astype(np.float32) / 32768.0


def slice_windows(audio: np.ndarray) -> list[np.ndarray]:
    if len(audio) < WINDOW_SAMPLES:
        padded = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
        padded[: len(audio)] = audio
        return [padded]
    hop_samples = int(TARGET_RATE * HOP_S)
    windows = []
    for start in range(0, len(audio) - WINDOW_SAMPLES + 1, hop_samples):
        windows.append(audio[start : start + WINDOW_SAMPLES])
    return windows


def make_contact_sheet(faces_dir: Path, out_path: Path) -> None:
    cell_w, cell_h = 320, 240
    cols = 3
    rows = 2
    sheet = Image.new("RGB", (cell_w * cols, cell_h * rows), (40, 40, 40))
    for i, state in enumerate(STATES):
        face = Image.open(faces_dir / f"{state}.png").convert("RGB")
        x = (i % cols) * cell_w
        y = (i // cols) * cell_h
        sheet.paste(face, (x, y))
    sheet.save(out_path)


def main() -> int:
    p = argparse.ArgumentParser(description="Budgie Buddy offline replay test")
    p.add_argument("wav", type=Path, help="path to a 16kHz mono WAV")
    p.add_argument("--yamnet", type=Path, default=DEFAULT_YAMNET)
    p.add_argument("--classifier", type=Path, default=DEFAULT_CLASSIFIER)
    p.add_argument("--faces", type=Path, default=DEFAULT_FACES)
    p.add_argument("--out", type=Path, default=DEVICE_DIR / "replay_frames")
    args = p.parse_args()

    print(f"Loading {args.wav}...")
    audio = load_wav_mono_16k(args.wav)
    windows = slice_windows(audio)
    print(f"  {len(windows)} windows of {WINDOW_SAMPLES/TARGET_RATE:.1f}s\n")

    print(f"Loading pipeline (yamnet={args.yamnet}, classifier={args.classifier})...")
    pipeline = Pipeline(args.yamnet, args.classifier)
    state_machine = StateMachine(classes=pipeline.classes)

    print(f"Initializing FileDisplay (faces={args.faces}, out={args.out})...\n")
    display = FileDisplay(args.faces, out_dir=args.out)

    timeline: list[tuple[float, str, str, float | None]] = []
    last_displayed: str | None = None

    for i, window in enumerate(windows):
        t = i * HOP_S

        if not is_active(window, pipeline.vad_threshold):
            raw, probs = QUIET, None
            top_conf = None
        else:
            raw, probs = pipeline.predict(window)
            top_conf = float(probs.max())

        displayed = state_machine.update(raw, probs, now=t)
        display.show(displayed)
        timeline.append((t, raw, displayed, top_conf))

        change_marker = "  " if displayed == last_displayed else " *"
        conf_str = f" {top_conf:.2f}" if top_conf is not None else "  -- "
        print(f"  t={t:5.1f}s {change_marker} raw={raw:<13} disp={displayed:<13} top_conf={conf_str}")
        last_displayed = displayed

    print()
    print("==== State change timeline ====")
    prev = None
    for t, _raw, disp, _ in timeline:
        if disp != prev:
            print(f"  t={t:5.1f}s -> {disp}")
            prev = disp

    sheet_path = args.out / "contact.png"
    make_contact_sheet(args.faces, sheet_path)
    print(f"\nWrote {len(timeline)} frames to {args.out}")
    print(f"Wrote contact sheet to {sheet_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
