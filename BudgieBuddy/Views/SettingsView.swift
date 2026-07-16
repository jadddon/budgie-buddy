import SwiftUI

struct SettingsView: View {
    @Environment(BudgieBuddyModel.self) private var model
    @State private var confirmingClear = false

    var body: some View {
        @Bindable var model = model

        List {
            Section {
                ForEach(BudgieMood.toggleable) { mood in
                    moodRow(mood)
                }
            } header: {
                Text("Moods").artworkText()
            } footer: {
                Text("Toggle moods on/off. Adjust sensitivity to control detection threshold.")
                    .artworkText()
            }

            Section {
                VStack(alignment: .leading) {
                    HStack {
                        Text("Bird detection filter")
                        Spacer()
                        Text(String(format: "%.2f", model.birdGate))
                            .foregroundStyle(.secondary)
                            .monospacedDigit()
                    }
                    Slider(value: $model.birdGate, in: 0...0.30)
                }
            } footer: {
                Text("Filters out non-bird sounds. Increase if household noise triggers false readings.")
                    .artworkText()
            }

            Section {
                Button(role: .destructive) {
                    confirmingClear = true
                } label: {
                    Label("Clear mood history", systemImage: "trash")
                }
            } header: {
                Text("History").artworkText()
            }

            Section {
                NavigationLink {
                    AboutView()
                } label: {
                    Label("How Budgie Buddy works", systemImage: "info.circle")
                }
            } header: {
                Text("About").artworkText()
            } footer: {
                Text("Audio is analyzed locally and immediately discarded. Nothing is recorded or sent anywhere.")
                    .artworkText()
            }
        }
        .artworkBackground()
        .navigationTitle("Settings")
        .confirmationDialog("Clear all mood history?",
                            isPresented: $confirmingClear,
                            titleVisibility: .visible) {
            Button("Clear history", role: .destructive) { model.history.clear() }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("This cannot be undone.")
        }
    }

    // MARK: - One mood

    /// A mood's on/off toggle, plus a sensitivity slider for the four detected
    /// sounds. `alert` is a temporal pattern with no threshold, so it's toggle-only.
    @ViewBuilder
    private func moodRow(_ mood: BudgieMood) -> some View {
        let enabled = Binding(
            get: { model.isEnabled(mood) },
            set: { model.setEnabled(mood, $0) }
        )

        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 12) {
                mood.faceImage.frame(width: 30, height: 30)
                VStack(alignment: .leading, spacing: 1) {
                    Text(mood.title).font(.body)
                    Text(mood.tagline).font(.caption2).foregroundStyle(.secondary)
                }
                Spacer()
                Toggle("", isOn: enabled).labelsHidden()
            }

            if model.isEnabled(mood), mood.hasSensitivity {
                sensitivitySlider(mood)
                    .transition(.opacity)
            }
        }
        .padding(.vertical, 2)
        .animation(.easeInOut(duration: 0.2), value: model.isEnabled(mood))
    }

    private func sensitivitySlider(_ mood: BudgieMood) -> some View {
        // Inverted so dragging right reads as "more sensitive" — which is a LOWER
        // threshold. The stored value is the threshold; the slider shows 1 - it.
        let sensitivity = Binding(
            get: { 1.0 - Double(model.threshold(for: mood)) },
            set: { model.setThreshold(mood, Float(1.0 - $0)) }
        )
        return VStack(spacing: 2) {
            Slider(value: sensitivity, in: 0.25...0.75) {
                Text("Sensitivity")
            } minimumValueLabel: {
                Image(systemName: "tortoise").font(.caption2).foregroundStyle(.secondary)
            } maximumValueLabel: {
                Image(systemName: "hare").font(.caption2).foregroundStyle(.secondary)
            }
            HStack {
                Text("Less sensitive").font(.caption2).foregroundStyle(.secondary)
                Spacer()
                Text(sensitivityLabel(model.threshold(for: mood), mood: mood))
                    .font(.caption2.weight(.medium))
                    .foregroundStyle(mood.tintDeep)
                Spacer()
                Text("More sensitive").font(.caption2).foregroundStyle(.secondary)
            }
        }
        .padding(.leading, 42)   // align under the title, past the face
    }

    private func sensitivityLabel(_ threshold: Float, mood: BudgieMood) -> String {
        if mood == .alert {
            // For alert, threshold maps to occurrence requirements
            let occurrences = Int(1 + (threshold - 0.25) * 4)
            switch occurrences {
            case 1: return "Very high"
            case 2: return "Medium"
            default: return "Low"
            }
        } else {
            switch threshold {
            case ..<0.35: return "Very high"
            case ..<0.50: return "High"     // 0.40 = the shipped angry default
            case ..<0.65: return "Medium"
            default: return "Low"
            }
        }
    }
}
