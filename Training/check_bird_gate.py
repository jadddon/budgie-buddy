#!/usr/bin/env python3
"""Empirically test the bird-presence gate before the app relies on it.

Hypothesis: YAMNet's own "Bird" classes fire on budgie vocalisations (chatter,
contact-call, angry) but NOT on beak-grinding, which is a quiet non-vocal
scratchy sound. If true, the gate must only suppress the ACTIVE classes, never
beak-grind.

We also need a sense of what the gate scores on non-bird household noise, since
the whole point is to stop a passing truck from rendering an angry face.

Usage: python tools/check_bird_gate.py
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")

PROJECT = Path(__file__).resolve().parent.parent
WINDOW = 48000


def main() -> int:
    import librosa
    import coremltools as ct

    model = ct.models.MLModel(str(PROJECT / "ios" / "BudgieBuddy" / "Resources" / "YAMNetEmbedding.mlpackage"))
    bird = json.loads(
        (PROJECT / "ios" / "BudgieBuddy" / "Resources" / "yamnet_bird_classes.json").read_text()
    )
    idx = bird["indices"]
    print(f"Gating on classes {idx} -> {bird['names']}\n")

    def bird_score(window: np.ndarray) -> float:
        """Max over the bird classes — the gate the app will use."""
        s = np.asarray(model.predict({"waveform": window})["scores"]).flatten()
        return float(s[idx].max())

    def windows(audio: np.ndarray):
        if len(audio) < WINDOW:
            padded = np.zeros(WINDOW, dtype=np.float32)
            padded[: len(audio)] = audio
            yield padded
            return
        for start in range(0, len(audio) - WINDOW + 1, 16000):
            yield audio[start : start + WINDOW]

    print(f"{'class':<14} {'clips':>5} {'p10':>7} {'median':>7} {'p90':>7}")
    print("-" * 46)

    results: dict[str, np.ndarray] = {}
    for cls_dir in sorted((PROJECT / "data" / "clean").iterdir()):
        if not cls_dir.is_dir():
            continue
        scores: list[float] = []
        n = 0
        for wav in sorted(cls_dir.glob("*.wav")):
            audio, _ = librosa.load(wav, sr=16000, mono=True)
            scores.extend(bird_score(w) for w in windows(audio.astype(np.float32)))
            n += 1
        if not scores:
            continue
        a = np.array(scores)
        results[cls_dir.name] = a
        print(f"{cls_dir.name:<14} {n:>5} {np.percentile(a,10):>7.3f} "
              f"{np.median(a):>7.3f} {np.percentile(a,90):>7.3f}")

    # Synthetic non-bird noise: what the gate does on stuff that isn't a budgie.
    print()
    rng = np.random.RandomState(0)
    t = np.arange(WINDOW) / 16000.0
    noise = {
        "white noise": (rng.randn(WINDOW) * 0.1).astype(np.float32),
        "low rumble": (0.3 * np.sin(2 * np.pi * 80 * t)).astype(np.float32),
        "silence": np.zeros(WINDOW, dtype=np.float32),
    }
    for name, sig in noise.items():
        print(f"{name:<14} {'':>5} {'':>7} {bird_score(sig):>7.3f}")

    # The decision this script exists to make.
    print()
    active = [c for c in ("chatter", "contact-call", "angry") if c in results]
    if not active or "beak-grind" not in results:
        print("  (not enough classes on disk to conclude)")
        return 0

    active_p10 = min(float(np.percentile(results[c], 10)) for c in active)
    grind_med = float(np.median(results["beak-grind"]))
    print(f"  worst-case ACTIVE (p10 across {active}): {active_p10:.3f}")
    print(f"  median beak-grind:                      {grind_med:.3f}")
    if grind_med < active_p10:
        print("\n  ✓ Confirmed: beak-grind scores LOWER on bird-ness than the active\n"
              "    classes. A hard gate would suppress it. Gate ACTIVE classes only.")
    else:
        print("\n  ✗ Hypothesis wrong — beak-grind scores as bird-like as the active\n"
              "    classes. A single gate for all classes would be safe after all.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
