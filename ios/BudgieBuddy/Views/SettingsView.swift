import SwiftUI

struct SettingsView: View {
    @Environment(BudgieBuddyModel.self) private var model
    @State private var confirmingClear = false

    var body: some View {
        @Bindable var model = model

        List {
            Section {
                VStack(alignment: .leading) {
                    HStack {
                        Text("Angry sensitivity")
                        Spacer()
                        Text(label(for: model.angryThreshold))
                            .foregroundStyle(.secondary)
                    }
                    // Inverted: dragging right = MORE sensitive = LOWER threshold.
                    Slider(
                        value: Binding(
                            get: { 1.0 - Double(model.angryThreshold) },
                            set: { model.angryThreshold = Float(1.0 - $0) }
                        ),
                        in: 0.25...0.75
                    )
                    HStack {
                        Text("Less sensitive").font(.caption2).foregroundStyle(.secondary)
                        Spacer()
                        Text("More sensitive").font(.caption2).foregroundStyle(.secondary)
                    }
                }
            } header: {
                Text("Detection").artworkText()
            } footer: {
                // No raw emoji in strings — the system emoji font isn't always
                // present (the Simulator has none), and it renders as a "?" box.
                // The bundled face images are the only safe way to show one.
                Text("How readily Budgie Buddy calls something angry. The default is deliberately sensitive — it would rather flag a grumpy moment that wasn't than miss a real one. Turn it down if you're seeing angry faces more often than your bird deserves.")
                    .artworkText()
            }

            Section {
                VStack(alignment: .leading) {
                    HStack {
                        Text("Ignore non-bird sounds")
                        Spacer()
                        Text(String(format: "%.2f", model.birdGate))
                            .foregroundStyle(.secondary)
                            .monospacedDigit()
                    }
                    Slider(value: $model.birdGate, in: 0...0.30)
                }
            } footer: {
                Text("Budgie Buddy checks whether a sound is even a bird before reporting chattering, calling, or anger — so a passing truck doesn't become an angry face. Raise this if household noise is being read as your bird. Beak grinding is always exempt: it's a quiet, scratchy sound that doesn't register as \"bird\" at all.")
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
                Text("Everything happens on your phone. Audio is never recorded, stored, or sent anywhere — each 3-second window is classified and immediately discarded.")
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
            Text("This permanently deletes every logged mood. It can't be undone.")
        }
    }

    private func label(for threshold: Float) -> String {
        switch threshold {
        case ..<0.35: "Very high"
        case ..<0.50: "High"     // 0.40 = the Pi default
        case ..<0.65: "Medium"
        default: "Low"
        }
    }
}
