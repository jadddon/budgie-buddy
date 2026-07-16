# Budgie Buddy iOS App

SwiftUI app for real-time budgie mood detection using Core ML.

## Requirements

- iOS 17.0+
- Xcode 15+
- iPhone or iPad with microphone access

## Architecture

### Models
- `BudgieBuddyModel.swift` - Main app state and audio pipeline
- `Classifier.swift` - Core ML inference wrapper
- `StateMachine.swift` - Temporal smoothing and rules
- `MoodHistory.swift` - Mood logging and persistence

### Views
- `LiveFaceView.swift` - Main screen with mood display
- `HistoryView.swift` - Timeline and calendar of past moods
- `MoodGuideView.swift` - Educational guide about budgie sounds
- `SettingsView.swift` - Sensitivity and filter adjustments
- `AboutView.swift` - Technical details and privacy info

### Audio
- `AudioListener.swift` - Real-time audio capture at 16 kHz

## Core ML Model

The app uses YAMNet for feature extraction:
- Input: 3-second audio at 16 kHz
- Output: 1024-dimensional embeddings
- Classification: Logistic regression on embeddings

## Building

1. Open `BudgieBuddy.xcodeproj`
2. Select your development team
3. Build for iOS 17+ device or simulator
4. Grant microphone permission when prompted

## Privacy

- All processing happens on-device
- Audio is never recorded or transmitted
- Only mood classifications are saved locally