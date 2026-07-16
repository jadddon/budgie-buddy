import SwiftUI

/// How Budgie Buddy actually works, for anyone curious enough to tap through.
///
/// Every number here is real — pulled from `models/training_report.txt` and the
/// constants in `StateMachine.swift`. If the model is retrained, update them.
struct AboutView: View {

    var body: some View {
        ScrollView {
            VStack(spacing: 24) {
                // Hero section
                VStack(spacing: 16) {
                    Image(systemName: "waveform.badge.mic")
                        .font(.system(size: 48))
                        .foregroundStyle(.tint)
                        .symbolRenderingMode(.hierarchical)
                    
                    Text("AI-powered mood detection")
                        .font(.title2.bold())
                    
                    Text("Real-time analysis of your budgie's vocalizations, running entirely on your device.")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal)
                }
                .padding(.vertical, 24)
                .frame(maxWidth: .infinity)
                .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 20))
                
                // How it works - visual pipeline
                VStack(alignment: .leading, spacing: 16) {
                    Label("How it works", systemImage: "cpu")
                        .font(.headline)
                        .foregroundStyle(.primary)
                    
                    VStack(alignment: .leading, spacing: 12) {
                        pipelineStep("mic", "Listen", "Captures audio at 16 kHz mono, 3-second rolling window", step: 1)
                        pipelineStep("waveform", "Filter", "VAD with adaptive RMS threshold (0.0009)", step: 2)
                        pipelineStep("brain", "Analyze", "YAMNet generates 1024-dim embeddings", step: 3)
                        pipelineStep("bird", "Classify", "Logistic regression on budgie-specific classes", step: 4)
                        pipelineStep("face.smiling", "Display", "EMA smoothing + temporal rules", step: 5)
                    }
                }
                .padding()
                .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))

                // Model stats
                VStack(spacing: 16) {
                    Label("Technical details", systemImage: "chart.xyaxis.line")
                        .font(.headline)
                    
                    HStack(spacing: 16) {
                        statCard("88%", "Test accuracy", icon: "checkmark.circle")
                        statCard("114", "Training clips", icon: "waveform")
                    }
                    
                    HStack(spacing: 16) {
                        statCard("16 kHz", "Sample rate", icon: "waveform.badge.mic")
                        statCard("1024-d", "Embedding size", icon: "cube")
                    }
                    
                    HStack(spacing: 16) {
                        statCard("3 sec", "Window size", icon: "timer")
                        statCard("1 Hz", "Update rate", icon: "arrow.triangle.2.circlepath")
                    }
                    
                    VStack(alignment: .leading, spacing: 8) {
                        Text("Model architecture")
                            .font(.caption.weight(.medium))
                            .foregroundStyle(.secondary)
                        
                        Text("YAMNet (MobileNetV1) → Logistic Regression")
                            .font(.caption)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(Color.secondary.opacity(0.1))
                            .clipShape(RoundedRectangle(cornerRadius: 8))
                        
                        Text("Classes: Angry, Chattering, Contact Call")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.top, 8)
                }
                .padding()
                .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
                
                // Key behaviors
                VStack(alignment: .leading, spacing: 12) {
                    Label("Smart behaviors", systemImage: "lightbulb")
                        .font(.headline)
                    
                    behaviorRow("exclamationmark.triangle", "Anger priority", "Overrides other moods at 0.40 threshold")
                    behaviorRow("clock", "Sticky display", "Anger: 6s persist, Alert: 5s persist")
                    behaviorRow("shield", "Conservative", "Falls back to quiet below 0.65 confidence")
                    behaviorRow("line.3.horizontal.decrease", "Bird gate", "YAMNet bird score filters non-avian sounds")
                    behaviorRow("chart.line.uptrend.xyaxis", "Smoothing", "3-window EMA prevents flickering")
                }
                .padding()
                .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
                
                // Privacy
                HStack(spacing: 12) {
                    Image(systemName: "lock.shield.fill")
                        .font(.title2)
                        .foregroundStyle(.green)
                    
                    VStack(alignment: .leading, spacing: 4) {
                        Text("100% Private")
                            .font(.headline)
                        Text("Audio never leaves your device. Analyzed and immediately discarded.")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    Spacer()
                }
                .padding()
                .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
                
                // Footer
                Text("Made for Luna Goldberg-Sachs")
                    .font(.caption)
                    .foregroundStyle(.tertiary)
                    .padding(.top)
            }
            .padding()
        }
        .artworkBackground()
        .navigationTitle("About")
        .navigationBarTitleDisplayMode(.inline)
    }

    // MARK: - Components
    
    private func pipelineStep(_ icon: String, _ title: String, _ subtitle: String, step: Int) -> some View {
        HStack(spacing: 12) {
            // Step number
            Text("\(step)")
                .font(.caption.bold())
                .foregroundStyle(.white)
                .frame(width: 20, height: 20)
                .background(Circle().fill(Color.accentColor))
            
            // Icon
            Image(systemName: icon)
                .font(.title3)
                .foregroundStyle(.tint)
                .frame(width: 36, height: 36)
                .background(Circle().fill(.tint.opacity(0.1)))
            
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.subheadline.weight(.semibold))
                Text(subtitle)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Spacer()
        }
        .padding(.vertical, 4)
    }
    
    private func statCard(_ value: String, _ label: String, icon: String) -> some View {
        VStack(spacing: 8) {
            Image(systemName: icon)
                .font(.title2)
                .foregroundStyle(.tint)
            
            Text(value)
                .font(.title3.bold())
            
            Text(label)
                .font(.caption)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity)
        .padding()
        .background(Color.secondary.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))
    }
    
    private func behaviorRow(_ icon: String, _ title: String, _ subtitle: String) -> some View {
        HStack(spacing: 12) {
            Image(systemName: icon)
                .font(.callout)
                .foregroundStyle(.tint)
                .frame(width: 24)
            
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.subheadline.weight(.medium))
                Text(subtitle)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Spacer()
        }
        .padding(.vertical, 4)
    }
}
