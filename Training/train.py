#!/usr/bin/env python3
"""
Train the budgie mood classifier.

Pipeline:
  1. Load all clean clips from data/clean/<class>/
  2. Apply VAD to drop silent regions
  3. Generate augmented variants for each clip (per-class multiplier)
  4. Slice each clip into 3-second sliding windows (1s hop)
  5. Run BirdNET on each window to get a 1024-dim embedding
  6. Train a logistic regression classifier on embeddings
  7. Evaluate (split by source video to avoid leakage)
  8. Export the trained classifier as classifier.npz

Usage:
    python train.py

Requirements:
    pip install librosa numpy scikit-learn soundfile birdnet

Output:
    models/classifier.npz   — trained logistic regression weights + class names
    models/training_report.txt — per-class accuracy, confusion matrix
"""

import re
import sys
import json
import random
import warnings
from pathlib import Path
from collections import defaultdict, Counter

import numpy as np
import librosa
import soundfile as sf
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import classification_report, confusion_matrix

warnings.filterwarnings("ignore")

# ---------- Configuration ----------

PROJECT_DIR = Path.home() / "Desktop" / "budgie_buddy"
CLEAN_DIR = PROJECT_DIR / "data" / "clean"
MODELS_DIR = PROJECT_DIR / "models"

CLASSES = ["chatter", "contact-call", "beak-grind", "angry"]
# Note: 'mixed' is intentionally excluded. The "alert" state will be detected
# at inference time as a temporal pattern (chatter + angry within a short window),
# not as a separate model class. See deployment notes.

# How many augmented variants to generate per clip, per class
AUG_MULTIPLIER = {
    "chatter": 2,        # already plenty of data
    "contact-call": 4,
    "beak-grind": 4,
    "angry": 4,
}

# Audio parameters (must match what the device will record)
SAMPLE_RATE = 16000
WINDOW_SECONDS = 3.0
HOP_SECONDS = 1.0
WINDOW_SAMPLES = int(SAMPLE_RATE * WINDOW_SECONDS)
HOP_SAMPLES = int(SAMPLE_RATE * HOP_SECONDS)

# VAD parameters
VAD_FRAME_MS = 30                   # check energy in 30ms frames
VAD_PERCENTILE = 25                 # frames below this percentile = silence
VAD_MIN_ACTIVE_FRAC = 0.3           # window must be >=30% active to pass

RANDOM_SEED = 42
random.seed(RANDOM_SEED)
np.random.seed(RANDOM_SEED)


# ---------- Audio utilities ----------

def load_audio(path: Path) -> np.ndarray:
    """Load audio at SAMPLE_RATE, mono."""
    audio, _ = librosa.load(path, sr=SAMPLE_RATE, mono=True)
    return audio.astype(np.float32)


def parse_source_id(filename: str, cls: str) -> str:
    """
    Extract the source video ID from a filename.
    e.g., 'angry02k.wav' -> 'angry02', 'contact-call08a.wav' -> 'contact-call08'
    Files derived from the same source video share the same source_id.
    """
    stem = Path(filename).stem
    # Strip a trailing letter suffix (e.g., '02k' -> '02')
    match = re.match(rf"({re.escape(cls)}\d+)[a-z]?$", stem)
    if match:
        return match.group(1)
    return stem  # fallback: treat as its own source


# ---------- Augmentation ----------

def augment_audio(audio: np.ndarray, sr: int) -> np.ndarray:
    """Apply a random combination of audio augmentations."""
    out = audio.copy()

    # Pitch shift ±2 semitones
    if random.random() < 0.7:
        steps = random.uniform(-2, 2)
        out = librosa.effects.pitch_shift(out, sr=sr, n_steps=steps)

    # Time stretch 0.9x - 1.1x
    if random.random() < 0.7:
        rate = random.uniform(0.9, 1.1)
        out = librosa.effects.time_stretch(out, rate=rate)

    # Add white noise
    if random.random() < 0.5:
        target_snr_db = random.uniform(20, 30)
        signal_power = np.mean(out ** 2) + 1e-10
        noise_power = signal_power / (10 ** (target_snr_db / 10))
        noise = np.random.randn(len(out)).astype(np.float32) * np.sqrt(noise_power)
        out = out + noise

    # Volume jitter ±3 dB
    if random.random() < 0.5:
        gain_db = random.uniform(-3, 3)
        out = out * (10 ** (gain_db / 20))

    return out.astype(np.float32)


# ---------- VAD ----------

def is_window_active(window: np.ndarray, threshold: float) -> bool:
    """Check if a window contains enough active (non-silent) audio."""
    frame_len = int(SAMPLE_RATE * VAD_FRAME_MS / 1000)
    if len(window) < frame_len:
        return False
    rms = librosa.feature.rms(y=window, frame_length=frame_len, hop_length=frame_len)[0]
    active_frac = float(np.mean(rms > threshold))
    return active_frac >= VAD_MIN_ACTIVE_FRAC


def calibrate_vad_threshold(all_audio: list[np.ndarray]) -> float:
    """Estimate a global silence threshold from the quietest frames in the dataset."""
    all_rms = []
    frame_len = int(SAMPLE_RATE * VAD_FRAME_MS / 1000)
    for audio in all_audio:
        if len(audio) < frame_len:
            continue
        rms = librosa.feature.rms(y=audio, frame_length=frame_len, hop_length=frame_len)[0]
        all_rms.extend(rms.tolist())
    return float(np.percentile(all_rms, VAD_PERCENTILE))


# ---------- Windowing ----------

def slice_windows(audio: np.ndarray) -> list[np.ndarray]:
    """Slice an audio array into 3-second windows with 1-second hop. Pads short clips."""
    if len(audio) < WINDOW_SAMPLES:
        # Pad short clips with zeros to exactly one window
        padded = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
        padded[: len(audio)] = audio
        return [padded]

    windows = []
    for start in range(0, len(audio) - WINDOW_SAMPLES + 1, HOP_SAMPLES):
        windows.append(audio[start : start + WINDOW_SAMPLES])
    # Make sure we capture the tail
    if (len(audio) - WINDOW_SAMPLES) % HOP_SAMPLES != 0:
        windows.append(audio[-WINDOW_SAMPLES:])
    return windows


# ---------- BirdNET embeddings ----------

def get_birdnet_embedder():
    """
    Load BirdNET and return a function: window (3s @ 48kHz) -> 1024-dim embedding.
    Resamples our 16kHz windows to 48kHz internally.
    """
    try:
        from birdnet import SpeciesPredictions, predict_species_within_audio_files_v2_4
        # We use birdnet-analyzer's lower-level embedding API.
        # If that's not available in your install, fall back to running it as a subprocess.
        from birdnet.models.v2m4 import AudioModelV2M4Protobuf
        model = AudioModelV2M4Protobuf()

        def embed(window_16k: np.ndarray) -> np.ndarray:
            window_48k = librosa.resample(window_16k, orig_sr=SAMPLE_RATE, target_sr=48000)
            # Pad to exactly 3 seconds at 48kHz = 144000 samples
            if len(window_48k) < 144000:
                window_48k = np.pad(window_48k, (0, 144000 - len(window_48k)))
            else:
                window_48k = window_48k[:144000]
            embedding = model.embed_audio(window_48k.astype(np.float32))
            return np.asarray(embedding, dtype=np.float32).flatten()

        return embed

    except Exception as e:
        print(f"⚠️  Couldn't load birdnet package directly: {e}")
        print("   Falling back to YAMNet via tensorflow-hub.")
        return get_yamnet_embedder()


def get_yamnet_embedder():
    """Fallback: use YAMNet (general audio embeddings) instead of BirdNET."""
    import tensorflow_hub as hub
    yamnet = hub.load("https://tfhub.dev/google/yamnet/1")

    def embed(window_16k: np.ndarray) -> np.ndarray:
        # YAMNet wants 16kHz audio (matches our format), returns (n_frames, 1024)
        scores, embeddings, _ = yamnet(window_16k)
        # Mean-pool over time -> (1024,)
        return np.mean(embeddings.numpy(), axis=0).astype(np.float32)

    return embed


def stratified_group_split(y: np.ndarray, groups: np.ndarray, test_size: float, seed: int):
    """
    Split into train/test by source group, while ensuring each class is represented
    in both splits. For each class, randomly assigns ~test_size fraction of its
    distinct source groups to the test set.
    """
    rng = np.random.RandomState(seed)
    test_groups = set()
    classes = np.unique(y)
    # For each class, pick a fraction of its source groups for test
    for cls in classes:
        cls_mask = y == cls
        cls_groups = np.unique(groups[cls_mask])
        n_test = max(1, int(round(len(cls_groups) * test_size)))
        chosen = rng.choice(cls_groups, size=min(n_test, len(cls_groups)), replace=False)
        test_groups.update(chosen.tolist())

    test_mask = np.isin(groups, list(test_groups))
    test_idx = np.where(test_mask)[0]
    train_idx = np.where(~test_mask)[0]
    return train_idx, test_idx


# ---------- Main pipeline ----------

def main():
    if not CLEAN_DIR.exists():
        print(f"ERROR: {CLEAN_DIR} not found. Run after manual review is complete.")
        sys.exit(1)

    MODELS_DIR.mkdir(parents=True, exist_ok=True)

    # ---- Step 1: Load all clean clips ----
    print("Loading clean clips...")
    clips_by_class = defaultdict(list)  # class -> list of (source_id, audio)
    for cls in CLASSES:
        cls_dir = CLEAN_DIR / cls
        if not cls_dir.exists():
            print(f"  WARNING: {cls_dir} missing, skipping class")
            continue
        wav_files = sorted(cls_dir.glob("*.wav"))
        for wav in wav_files:
            try:
                audio = load_audio(wav)
                source_id = parse_source_id(wav.name, cls)
                clips_by_class[cls].append((source_id, wav.name, audio))
            except Exception as e:
                print(f"  Failed to load {wav.name}: {e}")
        print(f"  {cls}: {len(clips_by_class[cls])} clips")

    if not clips_by_class:
        print("ERROR: no clips loaded.")
        sys.exit(1)

    # ---- Step 2: Calibrate VAD threshold from all loaded audio ----
    print("\nCalibrating VAD threshold...")
    all_audio = [a for clips in clips_by_class.values() for (_, _, a) in clips]
    vad_threshold = calibrate_vad_threshold(all_audio)
    print(f"  Threshold: {vad_threshold:.6f} (RMS)")

    # ---- Step 3: Generate augmented variants and slice into windows ----
    print("\nGenerating augmented variants and slicing windows...")
    windows_data = []  # list of (class, source_id, window_audio)
    for cls, clips in clips_by_class.items():
        n_aug = AUG_MULTIPLIER.get(cls, 1)
        for source_id, fname, audio in clips:
            # Original (no augmentation)
            for w in slice_windows(audio):
                if is_window_active(w, vad_threshold):
                    windows_data.append((cls, source_id, w))
            # Augmented variants
            for _ in range(n_aug):
                aug = augment_audio(audio, SAMPLE_RATE)
                for w in slice_windows(aug):
                    if is_window_active(w, vad_threshold):
                        windows_data.append((cls, source_id, w))
        n_class = sum(1 for c, _, _ in windows_data if c == cls)
        print(f"  {cls}: {n_class} windows after VAD + augmentation")

    print(f"\nTotal training windows: {len(windows_data)}")

    # ---- Step 4: Extract embeddings ----
    print("\nLoading audio embedding model...")
    embed = get_birdnet_embedder()

    print("Extracting embeddings (this is the slow step)...")
    X = np.zeros((len(windows_data), 1024), dtype=np.float32)
    y_labels = []
    groups = []
    for i, (cls, source_id, w) in enumerate(windows_data):
        X[i] = embed(w)
        y_labels.append(cls)
        groups.append(source_id)
        if (i + 1) % 100 == 0:
            print(f"  {i+1}/{len(windows_data)}")

    classes_sorted = sorted(set(y_labels))
    class_to_idx = {c: i for i, c in enumerate(classes_sorted)}
    y = np.array([class_to_idx[c] for c in y_labels])
    groups = np.array(groups)

    # ---- Step 5: Split train/test by source video, ensuring all classes appear in test ----
    print("\nSplitting train/test by source video...")
    train_idx, test_idx = stratified_group_split(
        y, groups, test_size=0.20, seed=RANDOM_SEED
    )
    print(f"  Train: {len(train_idx)} windows from {len(set(groups[train_idx]))} sources")
    print(f"  Test:  {len(test_idx)} windows from {len(set(groups[test_idx]))} sources")
    # Verify every class appears in both splits
    train_classes = set(y[train_idx].tolist())
    test_classes = set(y[test_idx].tolist())
    missing_in_test = set(range(len(classes_sorted))) - test_classes
    if missing_in_test:
        missing_names = [classes_sorted[i] for i in missing_in_test]
        print(f"  ⚠️  WARNING: classes missing from test set: {missing_names}")

    # ---- Step 6: Train logistic regression ----
    print("\nTraining classifier...")
    clf = LogisticRegression(
        max_iter=2000,
        class_weight="balanced",
        C=1.0,
        random_state=RANDOM_SEED,
    )
    clf.fit(X[train_idx], y[train_idx])

    # ---- Step 7: Evaluate ----
    print("\nEvaluating...")
    train_acc = clf.score(X[train_idx], y[train_idx])
    test_acc = clf.score(X[test_idx], y[test_idx])
    print(f"  Train accuracy: {train_acc:.3f}")
    print(f"  Test accuracy:  {test_acc:.3f}")

    y_pred = clf.predict(X[test_idx])
    report = classification_report(
        y[test_idx], y_pred, target_names=classes_sorted, zero_division=0
    )
    cm = confusion_matrix(y[test_idx], y_pred)

    print("\nClassification report:")
    print(report)
    print("Confusion matrix (rows=true, cols=pred):")
    print(f"  Classes: {classes_sorted}")
    print(cm)

    # ---- Step 8: Save model ----
    print("\nSaving model...")
    np.savez(
        MODELS_DIR / "classifier.npz",
        weights=clf.coef_.astype(np.float32),
        bias=clf.intercept_.astype(np.float32),
        classes=np.array(classes_sorted),
        vad_threshold=np.float32(vad_threshold),
    )
    with open(MODELS_DIR / "training_report.txt", "w") as f:
        f.write(f"Train accuracy: {train_acc:.3f}\n")
        f.write(f"Test accuracy:  {test_acc:.3f}\n\n")
        f.write("Classification report:\n")
        f.write(report)
        f.write(f"\nConfusion matrix (rows=true, cols=pred):\n")
        f.write(f"Classes: {classes_sorted}\n")
        f.write(np.array2string(cm))
        f.write(f"\n\nVAD threshold (RMS): {vad_threshold:.6f}\n")

    print(f"\n✓ Done. Model saved to {MODELS_DIR / 'classifier.npz'}")
    print(f"✓ Report saved to {MODELS_DIR / 'training_report.txt'}")


if __name__ == "__main__":
    main()
