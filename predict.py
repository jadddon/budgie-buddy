#!/usr/bin/env python3
"""
Run the trained budgie classifier on an audio file.

Usage:
    python predict.py <path/to/audio.wav>
    python predict.py ~/Downloads/birdnoise.mp3

Loads the model from ~/Desktop/budgie_buddy/models/classifier.npz,
slices the audio into 3-second windows, runs each through YAMNet,
classifies, and prints results.
"""

import sys
import warnings
from pathlib import Path

import numpy as np
import librosa

warnings.filterwarnings("ignore")

# ---------- Configuration ----------

PROJECT_DIR = Path.home() / "Desktop" / "budgie_buddy"
MODEL_PATH = PROJECT_DIR / "models" / "classifier.npz"

SAMPLE_RATE = 16000
WINDOW_SECONDS = 3.0
HOP_SECONDS = 1.0
WINDOW_SAMPLES = int(SAMPLE_RATE * WINDOW_SECONDS)
HOP_SAMPLES = int(SAMPLE_RATE * HOP_SECONDS)

# Per-class confidence thresholds (from training analysis)
CONFIDENCE_THRESHOLDS = {
    "angry": 0.85,
    "beak-grind": 0.65,
    "chatter": 0.60,
    "contact-call": 0.65,
}

# Emoji map for readable output
EMOJI = {
    "angry": "😡",
    "beak-grind": "😌",
    "chatter": "😊",
    "contact-call": "🤗",
}


def load_audio(path):
    """Load audio at SAMPLE_RATE, mono. Works for wav, mp3, m4a, etc."""
    audio, _ = librosa.load(path, sr=SAMPLE_RATE, mono=True)
    return audio.astype(np.float32)


def slice_windows(audio):
    """Slice audio into 3-second windows with 1-second hop."""
    if len(audio) < WINDOW_SAMPLES:
        padded = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
        padded[: len(audio)] = audio
        return [padded]
    windows = []
    for start in range(0, len(audio) - WINDOW_SAMPLES + 1, HOP_SAMPLES):
        windows.append(audio[start : start + WINDOW_SAMPLES])
    if (len(audio) - WINDOW_SAMPLES) % HOP_SAMPLES != 0:
        windows.append(audio[-WINDOW_SAMPLES:])
    return windows


def is_window_active(window, threshold):
    """VAD: check if window has enough non-silent frames."""
    frame_len = int(SAMPLE_RATE * 30 / 1000)  # 30ms frames
    if len(window) < frame_len:
        return False
    rms = librosa.feature.rms(y=window, frame_length=frame_len, hop_length=frame_len)[0]
    active_frac = float(np.mean(rms > threshold))
    return active_frac >= 0.3


def softmax(x):
    """Stable softmax for converting raw scores to probabilities."""
    x = x - np.max(x)
    e = np.exp(x)
    return e / np.sum(e)


def main():
    if len(sys.argv) < 2:
        print("Usage: python predict.py <path/to/audio.wav>")
        sys.exit(1)

    audio_path = Path(sys.argv[1]).expanduser()
    if not audio_path.exists():
        print(f"ERROR: file not found: {audio_path}")
        sys.exit(1)

    if not MODEL_PATH.exists():
        print(f"ERROR: model not found at {MODEL_PATH}")
        sys.exit(1)

    # ---- Load model ----
    print(f"Loading model from {MODEL_PATH}...")
    data = np.load(MODEL_PATH, allow_pickle=True)
    weights = data["weights"]            # shape: (n_classes, 1024)
    bias = data["bias"]                  # shape: (n_classes,)
    classes = list(data["classes"])      # ordered list of class names
    vad_threshold = float(data["vad_threshold"])
    print(f"  Classes: {classes}")
    print(f"  VAD threshold: {vad_threshold:.6f}")

    # ---- Load audio ----
    print(f"\nLoading audio from {audio_path}...")
    audio = load_audio(audio_path)
    duration = len(audio) / SAMPLE_RATE
    print(f"  Duration: {duration:.1f}s ({len(audio)} samples @ {SAMPLE_RATE}Hz)")

    # ---- Slice into windows ----
    windows = slice_windows(audio)
    print(f"  {len(windows)} windows of {WINDOW_SECONDS}s each")

    # ---- Load YAMNet ----
    print("\nLoading YAMNet (one-time download on first run)...")
    import tensorflow_hub as hub
    yamnet = hub.load("https://tfhub.dev/google/yamnet/1")

    # ---- Run inference on each window ----
    print("\nRunning inference...\n")
    print(f"{'Time':>8}  {'Predicted':>14}  {'Conf':>6}  {'Status':<30} All scores")
    print("-" * 100)

    results = []
    for i, window in enumerate(windows):
        start_time = i * HOP_SECONDS

        # VAD check
        if not is_window_active(window, vad_threshold):
            print(f"{start_time:>6.1f}s  {'silent':>14}  {'--':>6}  {'(below VAD threshold)':<30}")
            results.append("silent")
            continue

        # YAMNet embedding
        _, embeddings, _ = yamnet(window)
        embedding = np.mean(embeddings.numpy(), axis=0)  # (1024,)

        # Linear classifier: logits = W @ embedding + b
        logits = weights @ embedding + bias
        probs = softmax(logits)

        # Get top prediction
        top_idx = int(np.argmax(probs))
        top_class = classes[top_idx]
        top_conf = float(probs[top_idx])

        # Apply confidence threshold
        threshold = CONFIDENCE_THRESHOLDS.get(top_class, 0.5)
        if top_conf >= threshold:
            status = f"{EMOJI.get(top_class, '?')} CONFIDENT"
        else:
            status = f"  uncertain (need {threshold:.2f})"

        # Format all class probabilities
        all_scores = "  ".join(
            f"{c[:4]}={probs[j]:.2f}" for j, c in enumerate(classes)
        )

        print(f"{start_time:>6.1f}s  {top_class:>14}  {top_conf:>5.2f}  {status:<30} {all_scores}")
        results.append(top_class if top_conf >= threshold else f"~{top_class}")

    # ---- Summary ----
    print("\n" + "=" * 100)
    print("Summary:")
    from collections import Counter
    counts = Counter(results)
    for cls, count in counts.most_common():
        pct = 100 * count / len(results)
        emoji = EMOJI.get(cls.lstrip("~"), "")
        marker = " (uncertain)" if cls.startswith("~") else ""
        print(f"  {emoji} {cls.lstrip('~'):>14}{marker:>13}: {count}/{len(results)} windows ({pct:.0f}%)")

    # ---- Alert detection ----
    print("\nAlert pattern check:")
    has_chatter = any(r.lstrip("~") == "chatter" for r in results)
    has_angry = any(r.lstrip("~") == "angry" for r in results)
    if has_chatter and has_angry:
        print("  😳 ALERT pattern detected (chatter + angry both present)")
    else:
        print("  No alert pattern (need both chatter and angry within window)")


if __name__ == "__main__":
    main()
