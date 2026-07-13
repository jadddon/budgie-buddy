import SwiftUI

/// How Budgie Buddy actually works, for anyone curious enough to tap through.
///
/// Every number here is real — pulled from `models/training_report.txt` and the
/// constants in `StateMachine.swift`. If the model is retrained, update them.
struct AboutView: View {

    var body: some View {
        List {
            Section {
                Text("Budgie Buddy listens to your bird and guesses how it's feeling. It started life as a Raspberry Pi hidden inside a plush budgie, with a tiny LCD for a face. This is the same brain, without the soldering.")
                    .font(.callout)
            } header: {
                Text("What it is").artworkText()
            }

            // MARK: - Pipeline

            Section {
                step(1, "Listen",
                     "The microphone is resampled to 16 kHz mono. Budgie Buddy keeps a rolling 3-second window and re-reads it once a second.")
                step(2, "Ignore silence",
                     "A window is skipped unless enough of it is above the room's noise floor — measured live, since every room is different.")
                step(3, "Describe the sound",
                     "YAMNet, a neural network trained by Google on millions of YouTube clips, turns those 3 seconds into 1,024 numbers describing what the sound is like.")
                step(4, "Recognise the budgie",
                     "A small classifier — trained only on budgie recordings — reads those numbers and scores four sounds: chattering, contact calls, beak grinding, and anger.")
                step(5, "Decide the face",
                     "Scores are smoothed over several seconds so one odd reading can't flip the face, then a set of rules picks what to show.")
            } header: {
                Text("How it works").artworkText()
            } footer: {
                Text("All five steps run on your phone, about once a second. Nothing is uploaded.")
                    .artworkText()
            }

            // MARK: - The model

            Section {
                spec("Sound model", "YAMNet (AudioSet)")
                spec("Classifier", "Logistic regression on 1,024-dim embeddings")
                spec("Trained on", "114 hand-labelled budgie clips")
                spec("Accuracy", "88% on held-out recordings")
                spec("Runs on", "Core ML, on device")
            } header: {
                Text("The model").artworkText()
            } footer: {
                Text("Held-out means it was scored on birds it had never heard. Beak grinding is the easiest to spot (96%); chattering is the hardest (77%) because it shades into contact calls. Treat the face as a good guess, not a diagnosis.")
                    .artworkText()
            }

            // MARK: - The interesting rules

            Section {
                rule("Anger wins",
                     "If anger crosses its threshold it's shown, even when another sound scores higher. An angry bird is the one thing you'd actually want to know about.")
                rule("Anger lingers",
                     "Outbursts are brief. Once anger is detected the face holds it for a few seconds so you don't miss it while looking away.")
                rule("When in doubt, say nothing",
                     "If nothing is confident enough, Budgie Buddy shows the quiet face rather than guessing. It would rather tell you nothing than tell you something wrong.")
                rule("Is that even a bird?",
                     "Before reporting chattering, calling, or anger, Budgie Buddy checks whether the sound is bird-like at all — so a slammed door doesn't become an angry face. Beak grinding skips this check: it's so quiet and scratchy that it doesn't register as \"bird\", and testing it would suppress it entirely.")
            } header: {
                Text("Rules worth knowing").artworkText()
            }

            // MARK: - Privacy

            Section {
                Text("Audio never leaves your phone. Each 3-second window is analysed and immediately discarded — nothing is recorded, saved, or sent anywhere. The only thing kept is the mood history, stored on this device, which you can delete at any time in Settings.")
                    .font(.callout)
            } header: {
                Text("Privacy").artworkText()
            }

            Section {
                Text("Made for Luna Goldberg-Sachs.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .center)
            }
        }
        .artworkBackground()
        .navigationTitle("About")
        .navigationBarTitleDisplayMode(.inline)
    }

    // MARK: - Rows

    private func step(_ n: Int, _ title: String, _ body: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Text("\(n)")
                .font(.caption.monospacedDigit().weight(.bold))
                .foregroundStyle(.white)
                .frame(width: 22, height: 22)
                .background(Circle().fill(.tint))

            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(.subheadline.weight(.semibold))
                Text(body)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.vertical, 3)
    }

    private func spec(_ label: String, _ value: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(label)
            Spacer(minLength: 12)
            Text(value)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.trailing)
        }
        .font(.subheadline)
        .padding(.vertical, 1)
    }

    private func rule(_ title: String, _ body: String) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).font(.subheadline.weight(.semibold))
            Text(body)
                .font(.footnote)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.vertical, 3)
    }
}
