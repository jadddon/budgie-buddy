# Budgie Buddy 🦜

AI-powered mood detection for budgies. Real-time analysis of your bird's vocalizations, running entirely on your iPhone.

![iOS 17.0+](https://img.shields.io/badge/iOS-17.0+-blue.svg)
![Swift 5.9](https://img.shields.io/badge/Swift-5.9-orange.svg)
![Core ML](https://img.shields.io/badge/Core_ML-YAMNet-green.svg)

## Features

- **Real-time mood detection** - Identifies angry, chattering, contact calls, and alert states
- **100% on-device** - No internet required, audio never leaves your phone
- **Visual feedback** - Emoji faces show your budgie's current mood
- **Mood history** - Track patterns over time with calendar view
- **Adjustable sensitivity** - Fine-tune detection thresholds for each mood
- **Smart filtering** - Ignores non-bird sounds to prevent false alerts

## How It Works

1. **Audio capture** - 3-second windows at 16 kHz
2. **Feature extraction** - YAMNet neural network generates embeddings
3. **Classification** - Budgie-specific model trained on 114 recordings
4. **Smoothing** - Temporal rules prevent flickering
5. **Display** - Shows appropriate emoji for detected mood

## Technical Details

- **Model**: YAMNet (MobileNetV1) → Logistic Regression
- **Accuracy**: 88% on held-out test set
- **Classes**: Angry, Chattering, Contact Call
- **Update rate**: 1 Hz
- **Embedding size**: 1024-dimensional

## Quick Start

### iOS App
1. Clone the repository
2. Open `BudgieBuddy.xcodeproj` in Xcode 15+
3. Select your development team in Signing & Capabilities
4. Build and run on iOS 17+ device or simulator

### Training Pipeline
1. Install Python dependencies: `pip install -r Training/requirements.txt`
2. Review training data in `Training/data/clean/`
3. Run training: `python Training/train.py`
4. Test model: `python Training/predict.py <audio_file>`

## Project Structure

```
budgie_buddy/
├── BudgieBuddy/               # iOS app source code
│   ├── Models/                # Core ML integration & state management
│   ├── Views/                 # SwiftUI user interface
│   ├── Audio/                 # Real-time audio capture
│   └── Resources/             # YAMNet model & assets
├── BudgieBuddy.xcodeproj/     # Xcode project
├── Training/                  # Machine learning pipeline
│   ├── data/                  # 114 labeled budgie recordings
│   │   ├── clean/             # Training dataset (4 classes)
│   │   └── raw/               # Original YouTube clips
│   ├── models/                # Trained classifier weights
│   ├── train.py               # Model training script
│   ├── predict.py             # Inference testing
│   └── scrape.py              # Dataset collection
└── Archive/                   # Historical implementations
    └── raspberry-pi/          # Original hardware prototype
```

## Training Data

The model was trained on 114 manually labeled budgie recordings:
- Angry: Sharp squawks and distress calls
- Chattering: Happy warbling and social sounds
- Contact Call: "Where are you?" calls to flock
- (Beak grinding removed - too quiet to reliably detect)

## Privacy

- Audio is processed locally using Core ML
- Each 3-second window is immediately discarded
- Only mood classifications are saved to device
- No network connections or data collection

## Origins

Started as a Raspberry Pi device with a tiny LCD screen hidden in a plush budgie toy. This iOS version brings the same AI brain to your phone without the soldering.

## License

MIT License - See [LICENSE](LICENSE) file

## Acknowledgments

- YAMNet by Google Research for audio embeddings
- Training data collected from YouTube budgie recordings
- Built for Luna Goldberg-Sachs 🦜

---

*Note: This is not veterinary software. Treat mood readings as fun insights, not medical diagnosis.*