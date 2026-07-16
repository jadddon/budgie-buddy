# Budgie Buddy Training Pipeline

Machine learning pipeline for training a budgie mood classifier using YAMNet embeddings.

## Overview

This pipeline trains a lightweight classifier to recognize budgie vocalizations by:
1. Using YAMNet (pre-trained on AudioSet) for feature extraction
2. Training logistic regression on budgie-specific classes
3. Achieving 88% accuracy on held-out test data

## Dataset

### Structure
- `data/clean/` - 114 manually labeled audio clips
  - `angry/` - 31 clips of distress calls
  - `chatter/` - 26 clips of happy warbling
  - `contact-call/` - 21 clips of flock calls
  - `beak-grind/` - 27 clips (not used in iOS app)
  - `mixed/` - Ambiguous clips (excluded from training)

### Collection Process
1. Source videos from YouTube (`data/urls.csv`)
2. Download with `scrape.py`
3. Manual review and trimming in Audacity
4. 70/30 train/test split

## Training Process

### Setup
```bash
pip install -r requirements.txt
```

### Train Model
```bash
python train.py
```

This will:
- Load audio files from `data/clean/`
- Extract YAMNet embeddings (1024-dim vectors)
- Train logistic regression classifier
- Save model to `models/classifier.npz`
- Print accuracy metrics

### Test Inference
```bash
python predict.py path/to/audio.wav
```

## Model Architecture

```
Audio (3s @ 16kHz) 
  → YAMNet (MobileNetV1)
  → 1024-dim embedding
  → Logistic Regression
  → Class probabilities
```

## Key Parameters

- **Window size**: 3 seconds
- **Sample rate**: 16 kHz
- **VAD threshold**: 0.0009 RMS
- **Embedding size**: 1024
- **Classes**: 4 (angry, beak-grind, chatter, contact-call)

## Performance

Per-class test accuracy:
- Angry: 92%
- Chatter: 77% 
- Contact Call: 89%
- Beak Grind: 96%
- **Overall: 88%**

## Files

- `train.py` - Main training script
- `predict.py` - Inference testing
- `scrape.py` - YouTube data collection
- `models/classifier.npz` - Trained weights
- `models/training_report.txt` - Detailed metrics