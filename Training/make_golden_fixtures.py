#!/usr/bin/env python3
"""Run real bird audio through the Core ML model + Python StateMachine, and
dump the result as a golden fixture for the Swift port to be tested against.

This is the contract between the Pi implementation and the iOS one: given the
same audio, Swift must produce the same probabilities AND the same sequence of
displayed states. If BudgieBuddyTests passes against this file, the iOS app
behaves exactly like the tuned device.

Writes: ios/BudgieBuddyTests/golden.json
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "device"))

import librosa  # noqa: E402
import coremltools as ct  # noqa: E402
from inference import (  # noqa: E402
    DEFAULT_THRESHOLDS, QUIET, TARGET_RATE, WINDOW_SAMPLES,
    StateMachine, is_active,
)

HOP_SAMPLES = TARGET_RATE * 1  # 1-second hop, as on the device


def main() -> int:
    wav = PROJECT / "bird_test.wav"
    if not wav.exists():
        print(f"missing {wav}")
        return 1

    print(f"Loading {wav.name}...")
    audio, _ = librosa.load(wav, sr=TARGET_RATE, mono=True)
    audio = audio.astype(np.float32)
    print(f"  {len(audio)/TARGET_RATE:.1f}s @ {TARGET_RATE}Hz")

    model = ct.models.MLModel(str(PROJECT / "ios" / "BudgieBuddy" / "Resources" / "YAMNetEmbedding.mlpackage"))
    d = np.load(PROJECT / "models" / "classifier.npz", allow_pickle=True)
    W, b = d["weights"], d["bias"]
    classes = [str(c) for c in d["classes"]]
    vad_threshold = float(d["vad_threshold"])
    print(f"  classes={classes} vad_threshold={vad_threshold:.6f}")

    sm = StateMachine(classes, thresholds=DEFAULT_THRESHOLDS)
    frames = []

    # Walk the file the way the device walks live audio: a 3s window advanced
    # 1s at a time, VAD-gated, through the classifier, through the state machine.
    for i, start in enumerate(range(0, len(audio) - WINDOW_SAMPLES + 1, HOP_SAMPLES)):
        window = audio[start : start + WINDOW_SAMPLES]
        now = float(i)  # 1 hop == 1 second

        if not is_active(window, vad_threshold):
            state = sm.update(QUIET, None, now)
            frames.append({"t": now, "active": False, "probs": None, "state": state})
            print(f"  t={now:5.1f}s  [silent]                              -> {state}")
            continue

        emb = np.asarray(model.predict({"waveform": window})["embedding"]).flatten()
        logits = W @ emb + b
        p = np.exp(logits - logits.max())
        p = (p / p.sum()).astype(np.float32)

        raw = classes[int(np.argmax(p))]
        state = sm.update(raw, p, now)
        frames.append({
            "t": now,
            "active": True,
            "probs": [round(float(x), 6) for x in p],
            "state": state,
        })
        probstr = "  ".join(f"{c}={x:.3f}" for c, x in zip(classes, p))
        print(f"  t={now:5.1f}s  {probstr}  raw={raw:<12} -> {state}")

    out_dir = PROJECT / "ios" / "BudgieBuddyTests"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "golden.json"
    out.write_text(json.dumps({
        "source": "bird_test.wav",
        "note": "Ground truth from the tuned Python pipeline. Swift must match.",
        "classes": classes,
        "thresholds": DEFAULT_THRESHOLDS,
        "vad_threshold": vad_threshold,
        "hop_seconds": 1.0,
        "window_samples": WINDOW_SAMPLES,
        "frames": frames,
    }, indent=2))

    states = [f["state"] for f in frames]
    print(f"\n  state sequence: {' -> '.join(states)}")
    print(f"  ✓ wrote {out} ({len(frames)} frames)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
