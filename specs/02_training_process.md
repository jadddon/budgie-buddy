# Budgie Mood Classifier — Training Process

End-to-end process for building the classifier model. From "no data" to "trained model file ready to deploy."

**Total time budget: ~half a day of active work**, mostly spent manually reviewing audio clips. Most steps run unattended.

---

## Schema

Four vocal classes that the model will learn:

| Class | Face | What it sounds like |
|---|---|---|
| `chatter` | 😊 | Sharp chirps and soft chatter — most common sound |
| `contact_call` | 🤗 | Drawn-out "tweeeet!" — calling for attention |
| `beak_grinding` | 😌 | Soft scratchy clicks — content, sleepy |
| `distress` | 😨 | Loud squawk or scream — alarmed |

Plus `quiet` 😴, which is handled by simple energy-based silence detection on the device — not by the model.

---

## Pipeline overview

```
1. SCRAPE      YouTube → raw audio files (WAV)
2. SEGMENT     Auto-split each file into candidate clips on energy gaps
3. REVIEW      Manually accept/reject each candidate (the bottleneck)
4. EMBED       Run BirdNET on accepted clips → 1024-dim feature vectors
5. AUGMENT     Pitch-shift, time-stretch, add noise to expand small classes
6. TRAIN       Fit a small classifier head on the embeddings
7. EVALUATE    Check accuracy on held-out clips, tune confidence thresholds
8. EXPORT      Save as TFLite for the Pi
```

Steps 1, 2, 4, 5, 6, 7, 8 are scripted and run unattended. Step 3 is the only step that requires sitting at a computer.

---

## Step 1: Scrape YouTube

### Tools

- `yt-dlp` (downloads YouTube audio)
- `ffmpeg` (normalizes audio format)

```bash
pip install yt-dlp
# ffmpeg from your package manager: apt install ffmpeg / brew install ffmpeg
```

### Search queries per class

These are the search terms that return the most relevant content per class. The scraper will run each query, pull the top ~10 results, download audio only.

```python
QUERIES = {
    "chatter": [
        "happy budgie chirping",
        "budgie chatter",
        "parakeet sounds happy",
        "budgie morning chirps",
        "budgies talking to each other",
        "budgie ambient sounds",
        "parakeet chirping long",
        "budgie happy sounds",
        "budgie chirping in cage",
        "my budgie chirping",
    ],
    "contact_call": [
        "budgie contact call",
        "parakeet contact call",
        "budgie calling owner",
        "budgie calling for attention",
        "budgie wants attention sound",
        "budgie flock call",
        "parakeet whistle call",
        "budgie missing owner",
        "budgie loud whistle",
    ],
    "beak_grinding": [
        "budgie beak grinding",
        "parakeet beak grinding",
        "budgie grinding beak sleep",
        "happy budgie beak grinding",
        "budgie sleepy sounds",
        "budgie content beak grinding",
        "parakeet falling asleep sounds",
    ],
    "distress": [
        "budgie distress call",
        "scared budgie",
        "budgie alarm call",
        "budgie screaming",
        "budgie night fright",
        "budgie scared sounds",
        "budgie squawking loud",
        "parakeet alarm",
        "budgie panic",
        "budgie afraid noise",
    ],
}
```

### Filtering rules

- **Length cap: 2 minutes per video.** Long compilation videos contain too much non-target content. Short clips are usually focused on one behavior.
- **Skip "tutorial" / "training" videos.** Lots of human voice-over.
- **Skip videos where the title implies music or singing along.** "Budgie singing to music" pollutes the training set with non-bird audio.

### Output

Audio downloaded as 16kHz mono WAV files, organized into folders per class:

```
data/raw/
  chatter/
    happy_budgie_chirping_001.wav
    ...
  contact_call/
    ...
  beak_grinding/
    ...
  distress/
    ...
```

### Time

~30 minutes (mostly download wait). Run in the background while you do other things.

---

## Step 2: Auto-segment

Each downloaded WAV may contain multiple distinct sound events with silence between them. This step splits each file into individual candidate clips.

### Algorithm

1. Compute RMS energy in 100ms frames
2. Mark frames as "active" if energy > silence threshold
3. Group consecutive active frames into segments
4. Filter segments: keep those between 1 and 15 seconds
5. Pad each segment with 200ms of context on either side
6. Save each segment as its own WAV file

```python
# Conceptual logic
import librosa
import numpy as np

audio, sr = librosa.load(input_file, sr=16000)
frame_length = 1600  # 100ms at 16kHz
hop_length = 800     # 50ms hop

rms = librosa.feature.rms(y=audio, frame_length=frame_length, hop_length=hop_length)[0]
threshold = np.percentile(rms, 30)  # bottom 30% considered silence
active = rms > threshold

# Group active frames into segments, save each as a clip
# (full implementation in scripts/auto_segment.py)
```

### Output

```
data/clips/
  chatter/
    happy_budgie_chirping_001_seg00.wav
    happy_budgie_chirping_001_seg01.wav
    ...
```

A 2-minute video might produce 5-30 candidate clips. After this step you'll have hundreds of clips per class — most are good, some are garbage that need to be filtered out in the next step.

### Time

~15 minutes for the whole dataset. CPU-bound, runs unattended.

---

## Step 3: Manual review (the bottleneck)

This is the irreducible human step. You listen to each candidate clip and decide: keep or discard.

### What to keep

- Bird is the dominant sound
- Sound matches the intended class label
- No human voice (except very brief, in background)
- No music, TV, or pet noises in foreground

### What to discard

- Owner narrating the video
- Music playing
- Multiple birds (for v1 — confuses the model)
- Wrong category (a "chatter" clip that's actually a contact call → either relabel or delete)
- Clipping/distortion so bad you can't make out the sound

### Workflow

The fastest setup I've found:

1. Open clips folder in a file manager that has audio preview on hover (Finder on Mac, KDE Dolphin on Linux)
2. Hover to preview each file
3. Move bad ones to a `_rejected/` subfolder (or just delete)
4. Optional: relabel files that are mislabeled by moving them to the correct class folder

Alternatively, build a tiny web UI that plays clips one at a time with three buttons (keep / discard / wrong class). Worth the 30 minutes to write if you have hundreds of clips.

### Target yields after review

| Class | Target | Floor (don't go below) |
|---|---|---|
| `chatter` | 100 | 50 |
| `contact_call` | 50 | 25 |
| `beak_grinding` | 50 | 25 |
| `distress` | 30 | 15 |

If a class falls below the floor after review, run additional scrape queries (e.g. in another language — Russian "волнистый попугай" returns lots of pet content) before training.

### Time

~2-3 hours for the full target dataset. This is genuinely the longest step. Put on a podcast and just grind through it.

---

## Step 4: Extract embeddings with BirdNET

Rather than training a model from raw audio, use BirdNET (Cornell's pretrained bird audio model) as a feature extractor. It turns each 3-second audio clip into a 1024-dimensional vector that already encodes "what kind of bird sound this is." Your tiny classifier head then learns to map these vectors to the four classes.

### Why this works with so little data

BirdNET was pretrained on millions of hours of bird audio across ~3,000 species. The embedding space already separates different vocalization types extremely well. Training a fresh classifier from raw audio would need 10,000+ clips per class. Using BirdNET embeddings, ~30-100 clips per class is enough.

### Setup

```bash
pip install birdnet-analyzer
# or use the standalone TFLite model from the BirdNET-Analyzer repo
```

### Process

For each accepted clip:

1. Load audio at 48kHz mono (BirdNET's expected sample rate; resample from 16kHz)
2. Pad or trim to exactly 3 seconds
3. Run through BirdNET, request the embedding (not the species classification)
4. If clip is longer than 3 seconds, slide a 3-second window with 1-second hop and emit one embedding per window — this multiplies your effective dataset
5. Save embedding + label to a single file (e.g., `embeddings.npz`)

```python
# Conceptual
from birdnet import extract_embeddings

embeddings = []
labels = []
sources = []  # track source video for proper splitting later

for clip_path in all_clips:
    label = clip_path.parent.name  # folder name = class
    source = parse_source_video(clip_path.name)
    for window_embedding in extract_embeddings(clip_path, window=3.0, hop=1.0):
        embeddings.append(window_embedding)
        labels.append(label)
        sources.append(source)

np.savez("embeddings.npz", X=np.array(embeddings), y=np.array(labels), sources=np.array(sources))
```

### Output

A single `embeddings.npz` file containing the full training set. Probably ~1500-3000 rows (windows) total after the sliding-window expansion. Tiny file (~10 MB).

### Time

~5-15 minutes depending on dataset size.

---

## Step 5: Augmentation

To handle class imbalance (especially `distress` with 15-30 clips), apply audio-level augmentation **before** running BirdNET, then re-extract embeddings.

### Augmentations to apply

For each clip in a small class (target: 5x expansion):

| Augmentation | Range | Why |
|---|---|---|
| Pitch shift | ±2 semitones | Bird voices vary slightly in pitch |
| Time stretch | 0.9× to 1.1× | Calls vary in tempo |
| Add white noise | SNR 20-30 dB | Simulates background room noise |
| Add real background noise | SNR 15-25 dB | Use silent sections of YouTube videos as noise samples |

```python
import librosa
import numpy as np

def augment(audio, sr):
    # Pitch shift
    semitones = np.random.uniform(-2, 2)
    audio = librosa.effects.pitch_shift(audio, sr=sr, n_steps=semitones)
    # Time stretch
    rate = np.random.uniform(0.9, 1.1)
    audio = librosa.effects.time_stretch(audio, rate=rate)
    # Add noise
    noise = np.random.randn(len(audio)) * 0.005
    audio = audio + noise
    return audio
```

### Applying selectively

Only augment clips in classes below 50 examples. Don't augment `chatter` — it already has plenty of data, and aggressive augmentation can introduce artifacts that hurt accuracy.

After augmentation, your effective dataset per class might look like:

| Class | Real clips | After 3s windowing | After augmentation | Final training examples |
|---|---|---|---|---|
| `chatter` | 100 | ~500 | (none) | ~500 |
| `contact_call` | 50 | ~200 | (none) | ~200 |
| `beak_grinding` | 50 | ~200 | (none) | ~200 |
| `distress` | 30 | ~120 | 5x | ~600 |

Notice how aggressive augmentation actually pushes `distress` to be the *largest* class. Combined with class weighting in training, this strongly counteracts the data scarcity.

---

## Step 6: Train the classifier head

Two model options. Try logistic regression first — it's often startlingly good and trains in seconds. Move to MLP if you need a few extra accuracy points.

### Option A: Logistic regression (recommended starting point)

```python
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit

data = np.load("embeddings.npz")
X, y, sources = data["X"], data["y"], data["sources"]

# Split by SOURCE VIDEO, not by clip — critical to avoid data leakage
splitter = GroupShuffleSplit(n_splits=1, test_size=0.15, random_state=42)
train_idx, test_idx = next(splitter.split(X, y, groups=sources))

clf = LogisticRegression(
    max_iter=1000,
    class_weight="balanced",  # compensates for remaining class imbalance
    C=1.0,                     # tune via cross-validation
)
clf.fit(X[train_idx], y[train_idx])
print(f"Test accuracy: {clf.score(X[test_idx], y[test_idx]):.3f}")
```

### Option B: 2-layer MLP

```python
import torch
import torch.nn as nn

class ClassifierHead(nn.Module):
    def __init__(self, input_dim=1024, hidden_dim=128, num_classes=4):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(0.3),
            nn.Linear(hidden_dim, num_classes),
        )

    def forward(self, x):
        return self.net(x)

# Standard training loop with weighted cross-entropy loss
# (full implementation in scripts/train_classifier.py)
```

Train with:
- **Optimizer:** Adam, lr=1e-3
- **Loss:** Weighted cross-entropy (use sklearn's `compute_class_weight`)
- **Batch size:** 32
- **Epochs:** 50 with early stopping on validation loss
- **Regularization:** Dropout 0.3, weight decay 1e-4

### Critical: split by source video

If you split by clip (random), clips from the same YouTube video can end up in both train and test. The model then "learns" specific bird voices and looks great on test but fails on your friend's bird. Always split by `source` so all clips from one video are in either train or test, not both.

### Time

LR: ~5 seconds. MLP: ~2 minutes on a laptop CPU.

---

## Step 7: Evaluate

### Metrics to look at

- **Per-class precision and recall.** Overall accuracy hides problems with rare classes.
- **Confusion matrix.** Look for which classes get confused with which. If `contact_call` is often misclassified as `chatter`, that tells you something specific.
- **Held-out video accuracy.** This is the headline metric — accuracy on videos the model never saw during training.

```python
from sklearn.metrics import classification_report, confusion_matrix

predictions = clf.predict(X[test_idx])
print(classification_report(y[test_idx], predictions))
print(confusion_matrix(y[test_idx], predictions))
```

### Realistic accuracy targets

| Tier | Overall accuracy | Per-class recall (worst class) |
|---|---|---|
| Acceptable | 70% | 50% |
| Good | 80% | 65% |
| Excellent | 88% | 80% |

If your numbers are below acceptable, the issue is almost always one of:
1. Not enough data for the worst class — get more
2. Mislabeled training clips — re-review the worst class
3. Splitting by clip instead of by source video — fix the split

### Tune confidence thresholds

The model outputs a probability per class. At inference time, you'll only display a face if the top probability exceeds a threshold:

| Class | Confidence threshold | Why |
|---|---|---|
| `chatter` | 0.6 | Common, low-stakes |
| `contact_call` | 0.6 | Common, low-stakes |
| `beak_grinding` | 0.65 | Distinct sound, can afford slightly higher bar |
| `distress` | 0.8 | False alarm = owner runs to check unnecessarily |

Below threshold → show neutral 😶 face.

---

## Step 8: Export for the Pi

Convert the trained classifier to TFLite format for efficient inference on the Pi Zero 2 W.

### For logistic regression

LR weights are tiny (~16KB for 4 classes × 1024 features). Just save them as a numpy file and reimplement the matrix multiply on the device — no TFLite conversion needed.

### For MLP

```python
import tensorflow as tf

# After porting the PyTorch MLP to a Keras model with the same weights:
converter = tf.lite.TFLiteConverter.from_keras_model(keras_model)
converter.optimizations = [tf.lite.Optimize.DEFAULT]  # quantize to int8
tflite_model = converter.convert()

with open("classifier_head.tflite", "wb") as f:
    f.write(tflite_model)
```

### Final deployable artifacts

You'll ship two model files to the Pi:

1. `birdnet.tflite` (~50 MB, downloaded from BirdNET-Analyzer repo, frozen)
2. `classifier_head.tflite` (~150 KB, your trained head)

Plus a small `config.json` with the per-class confidence thresholds.

---

## Time summary

| Step | Active time | Wall-clock time |
|---|---|---|
| 1. Scrape | 5 min | 30 min (download wait) |
| 2. Auto-segment | 2 min | 15 min |
| 3. Manual review | 2-3 hours | 2-3 hours |
| 4. Extract embeddings | 2 min | 10 min |
| 5. Augment | 5 min | 15 min |
| 6. Train | 5 min | 5 min |
| 7. Evaluate | 30 min | 30 min |
| 8. Export | 5 min | 5 min |
| **Total** | **~3-4 hours** | **~5 hours** |

The full pipeline can be done in a single afternoon. The dominant cost by far is manual review — there's no shortcut for it, but it's a one-time cost.

---

## After v1: how to improve

If the deployed model isn't accurate enough on your friend's actual bird, the lever to pull is **bird-specific data**. Record clips of her bird vocalizing, label them, mix into the training set, and retrain. Even 10-20 clips of her actual bird per class will dramatically improve real-world performance because the model gets to see her exact voice and the exact mic/room acoustics.

But that's a v2 concern. Ship v1 first.

---

## Appendix: file layout

```
budgie-classifier/
├── data/
│   ├── raw/              # scraped YouTube WAVs
│   ├── clips/            # auto-segmented candidate clips
│   ├── reviewed/         # clips that survived manual review
│   └── embeddings.npz    # final feature vectors + labels
├── scripts/
│   ├── 01_scrape_youtube.py
│   ├── 02_auto_segment.py
│   ├── 03_review_ui.py        # optional simple labeling UI
│   ├── 04_extract_embeddings.py
│   ├── 05_augment.py
│   ├── 06_train.py
│   └── 07_export_tflite.py
├── models/
│   ├── birdnet.tflite
│   ├── classifier_head.tflite
│   └── config.json
└── notebooks/
    └── exploration.ipynb       # confusion matrices, per-class analysis
```
