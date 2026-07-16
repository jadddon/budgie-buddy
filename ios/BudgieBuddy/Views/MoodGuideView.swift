import SwiftUI

/// Reference section: what each budgie sound actually means.
///
/// This is the "so what" of the whole app. Reading a mood is only useful if the
/// owner knows what to do with it — that a contact call wants an answer, that
/// beak grinding is the highest compliment a budgie can pay you.
struct MoodGuideView: View {
    /// Ordered roughly happiest -> most upset, which is how people scan it.
    /// Note: beakGrind removed as it's too quiet to reliably detect
    private let order: [BudgieMood] = [.chatter, .contactCall, .quiet, .alert, .angry]

    var body: some View {
        List {
            Section {
                ForEach(order) { mood in
                    NavigationLink {
                        MoodDetailView(mood: mood)
                    } label: {
                        HStack(spacing: 14) {
                            mood.faceImage.frame(width: 38, height: 38)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(mood.title).font(.headline)
                                Text(mood.tagline)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .padding(.vertical, 4)
                    }
                }
            } header: {
                Text("Budgie sounds").artworkText()
            } footer: {
                Text("General guidance for budgie keepers — not veterinary advice. If you're worried about your bird's health, talk to an avian vet.")
                    .artworkText()
            }
        }
        .artworkBackground()
        .navigationTitle("Mood Guide")
    }
}

/// One mood, explained: what it sounds like, what it means, what to do.
struct MoodDetailView: View {
    let mood: BudgieMood

    var body: some View {
        ScrollView {
            VStack(spacing: 24) {
                VStack(spacing: 10) {
                    mood.faceImage.frame(width: 104, height: 104)
                    Text(mood.title)
                        .font(.system(.largeTitle, design: .rounded).weight(.bold))
                    Text(mood.tagline)
                        .font(.title3)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 28)
                // Solid card, same as the List rows on Guide/History. A translucent
                // tint here let the artwork read straight through the text.
                .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 20))
                .overlay(
                    RoundedRectangle(cornerRadius: 20)
                        .strokeBorder(mood.tint.opacity(0.45), lineWidth: 1.5)
                )

                section("What it sounds like", "waveform", mood.whatItSoundsLike)
                section("What it means", "bird", mood.whatItMeans)
                if let todo = mood.whatToDo {
                    section("What to do", "hand.raised", todo)
                }

                Text("General guidance for budgie keepers — not veterinary advice.")
                    .font(.caption2)
                    .artworkText()
                    .multilineTextAlignment(.center)
                    .padding(.top, 4)
            }
            .padding()
        }
        .artworkBackground()
        .navigationTitle(mood.title)
        .navigationBarTitleDisplayMode(.inline)
    }

    private func section(_ title: String, _ icon: String, _ body: String) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Label(title, systemImage: icon)
                .font(.headline)
                // The plain tint (e.g. angry's red) is low-contrast against the
                // warm artwork; tintDeep still reads as the mood colour but holds up.
                .foregroundStyle(mood.tintDeep)
            Text(body)
                .font(.body)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding()
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14))
    }
}
