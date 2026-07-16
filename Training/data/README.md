# Training Data

This directory contains the budgie vocalizations used to train the classifier.

## Structure

- `raw/` - Original recordings from YouTube (gitignored, can be recreated via `scrape.py`)
- `clean/` - Manually reviewed and trimmed clips used for training
  - `angry/` - Distress calls and squawks
  - `chatter/` - Happy warbling and social sounds
  - `contact-call/` - "Where are you?" flock calls
  - `beak-grind/` - Quiet grinding sounds (not used in iOS app)
- `urls.csv` - YouTube sources for reproducibility

## Dataset Stats

- 114 total training clips
- Manually labeled and trimmed in Audacity
- 88% test accuracy achieved

## Note

The `mixed/` folder contains ambiguous clips that were excluded from training.