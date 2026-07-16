import SwiftUI

/// The main screen: the budgie in its room, thinking whatever it's feeling.
///
/// The mood emoji is drawn *inside the thought bubble* of the background
/// illustration. That means its position has to track the artwork, not the
/// screen — see `BubbleAnchor`.
struct LiveFaceView: View {
    @Environment(BudgieBuddyModel.self) private var model
    @State private var showDebug = false
    @State private var showingInfo = false

    /// Where the thought bubble sits in `budgie_room.png`, in fractions of the
    /// artwork (not the screen). Tweak here if the illustration is ever re-cropped.
    private enum Bubble {
        /// Measured from budgie_room.png (853x1844): the bubble spans roughly
        /// x 52..744, y 78..739. Tuned by eye against the rendered screen.
        static let center = UnitPoint(x: 0.502, y: 0.228)
        /// Emoji width, as a fraction of the artwork's width. The bubble is ~0.81
        /// of the artwork wide; this fills it while staying clear of the scalloped
        /// edge (the zipper on 🤐 is the widest glyph, so it sets the limit).
        static let emojiWidth: CGFloat = 0.57
    }

    var body: some View {
        ZStack {
            scene
            
            // Info button overlay
            VStack {
                HStack {
                    Spacer()
                    Button {
                        showingInfo = true
                    } label: {
                        Image(systemName: "info.circle")
                            .font(.title2)
                            .foregroundStyle(.white)
                            .background(
                                Circle()
                                    .fill(.ultraThinMaterial)
                                    .frame(width: 44, height: 44)
                            )
                    }
                    .padding()
                }
                Spacer()
            }
            
            VStack {
                Spacer()
                caption
            }
            .padding(.horizontal)
            .padding(.bottom, 12)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .task { await model.start() }
        .sheet(isPresented: $showingInfo) {
            NavigationStack {
                AboutView()
                    .toolbar {
                        ToolbarItem(placement: .topBarTrailing) {
                            Button("Done") {
                                showingInfo = false
                            }
                            .fontWeight(.semibold)
                        }
                    }
            }
        }
    }

    // MARK: - Artwork + the face inside its thought bubble
    //
    // One GeometryReader owns both, so they share a coordinate space by
    // construction. The emoji is positioned in ARTWORK space, not screen space:
    // `scaledToFill` crops, so a screen-relative offset would slide the face out
    // of the bubble on any device whose aspect ratio isn't the artwork's.

    @ViewBuilder
    private var scene: some View {
        if let art = UIImage(named: "budgie_room") {
            GeometryReader { geo in
                let rect = drawnRect(of: art.size, in: geo.size)
                let side = rect.width * Bubble.emojiWidth

                ZStack {
                    Image(uiImage: art)
                        .resizable()
                        .scaledToFill()
                        .frame(width: geo.size.width, height: geo.size.height)
                        .clipped()

                    // Static. The face is a thought, not a creature — it holds
                    // still and only cross-fades when the mood actually changes.
                    model.mood.faceImage
                        .frame(width: side, height: side)
                        .id(model.mood)
                        .transition(.opacity)
                        .position(
                            x: rect.minX + rect.width * Bubble.center.x,
                            y: rect.minY + rect.height * Bubble.center.y
                        )
                        .animation(.easeInOut(duration: 0.45), value: model.mood)
                }
                .frame(width: geo.size.width, height: geo.size.height)
            }
            .ignoresSafeArea()
            .allowsHitTesting(false)
        } else {
            // Artwork not bundled — fall back to a mood-tinted gradient with the
            // face centred, so the app still runs and still reads clearly.
            ZStack {
                RadialGradient(
                    colors: [model.mood.tint.opacity(0.25), Color(.systemBackground)],
                    center: .center, startRadius: 40, endRadius: 420
                )
                model.mood.faceImage
                    .frame(width: 180, height: 180)
                    .offset(y: -120)
            }
            .animation(.easeInOut(duration: 0.8), value: model.mood)
            .ignoresSafeArea()
        }
    }

    /// The rect the artwork actually occupies once `scaledToFill` has cropped it.
    private func drawnRect(of art: CGSize, in container: CGSize) -> CGRect {
        guard art.width > 0, art.height > 0 else {
            return CGRect(origin: .zero, size: container)
        }
        let scale = max(container.width / art.width, container.height / art.height)
        let size = CGSize(width: art.width * scale, height: art.height * scale)
        return CGRect(
            x: (container.width - size.width) / 2,
            y: (container.height - size.height) / 2,
            width: size.width,
            height: size.height
        )
    }

    // MARK: - Caption

    /// Everything readable lives on one frosted card. The artwork behind it is
    /// busy and mid-toned, so plain text floating on top doesn't hold up.
    private var caption: some View {
        VStack(spacing: 4) {
            Text(model.mood.title)
                .font(.system(.title, design: .rounded).weight(.bold))
            Text(model.mood.tagline)
                .font(.subheadline)
                .foregroundStyle(.secondary)

            NavigationLink {
                MoodDetailView(mood: model.mood)
            } label: {
                Label("What does this mean?", systemImage: "info.circle")
                    .font(.footnote.weight(.medium))
            }
            .padding(.top, 2)

            statusBar
                .padding(.top, 10)
        }
        .multilineTextAlignment(.center)
        .frame(maxWidth: .infinity)
        .padding(.vertical, 14)
        .padding(.horizontal, 16)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 18))
        .overlay(
            RoundedRectangle(cornerRadius: 18)
                .strokeBorder(model.mood.tint.opacity(0.35), lineWidth: 1.5)
        )
        .animation(.easeInOut, value: model.mood)
    }

    // MARK: - Status

    @ViewBuilder
    private var statusBar: some View {
        VStack(spacing: 10) {
            switch model.status {
            case .listening:
                micMeter
            case .starting:
                Label("Starting…", systemImage: "hourglass")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            case .idle:
                Label("Not listening", systemImage: "mic.slash")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            case .permissionDenied:
                calloutCard(
                    icon: "mic.slash.fill",
                    title: "Microphone access needed",
                    message: "Budgie Buddy listens to your bird to read its mood.",
                    action: ("Open Settings", {
                        if let url = URL(string: UIApplication.openSettingsURLString) {
                            UIApplication.shared.open(url)
                        }
                    })
                )
            case .failed(let why):
                calloutCard(icon: "exclamationmark.triangle.fill",
                            title: "Couldn't start listening",
                            message: why,
                            action: ("Try again", { Task { await model.start() } }))
            }

            if showDebug { debugReadout }
        }
        .animation(.easeInOut, value: model.status)
    }

    private var micMeter: some View {
        VStack(spacing: 6) {
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule().fill(.ultraThinMaterial)
                    Capsule()
                        .fill(model.mood.tint)
                        .frame(width: geo.size.width * CGFloat(min(1, model.level)))
                        .animation(.easeOut(duration: 0.15), value: model.level)
                }
            }
            .frame(height: 6)

            Text("Listening")
                .font(.caption2)
                .foregroundStyle(.secondary)
        }
        // Double-tap to see what the model actually thinks — handy when the face
        // looks wrong and you want to know if it's the classifier or the state machine.
        .onTapGesture(count: 2) { withAnimation { showDebug.toggle() } }
    }

    private var debugReadout: some View {
        VStack(alignment: .leading, spacing: 3) {
            if let probs = model.lastProbs {
                ForEach(Array(BudgieMood.modelClasses.enumerated()), id: \.offset) { i, mood in
                    if i < probs.count {
                        HStack {
                            Text(mood.rawValue).font(.caption2.monospaced())
                            Spacer()
                            Text(String(format: "%.3f", probs[i])).font(.caption2.monospaced())
                        }
                    }
                }
            } else {
                Text("no active window")
                    .font(.caption2.monospaced())
                    .foregroundStyle(.secondary)
            }
            HStack {
                Text("bird-ness").font(.caption2.monospaced())
                Spacer()
                Text(String(format: "%.3f  (gate %.2f)", model.lastBirdConfidence, model.birdGate))
                    .font(.caption2.monospaced())
            }
            .foregroundStyle(model.lastBirdConfidence < model.birdGate ? .red : .green)
        }
        .padding(10)
        .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 8))
    }

    private func calloutCard(icon: String, title: String, message: String,
                             action: (String, () -> Void)?) -> some View {
        VStack(spacing: 8) {
            Label(title, systemImage: icon).font(.subheadline.weight(.semibold))
            Text(message)
                .font(.caption)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
            if let action {
                Button(action.0, action: action.1)
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
            }
        }
        .padding()
        .frame(maxWidth: .infinity)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14))
    }
}

/// Places content at a point defined in *artwork* coordinates, on top of a
/// background image drawn with `scaledToFill`.
///
/// This exists because `scaledToFill` crops. On a tall phone the artwork is
/// scaled to match the height and the sides are cut off; on a short/wide one the
/// top and bottom go instead. A plain `.offset` in screen fractions would slide
/// the emoji out of the thought bubble on any device whose aspect ratio isn't the
/// artwork's. So we recompute where the artwork actually landed, and anchor to that.
private struct BubbleAnchor<Content: View>: View {
    /// Size of the source artwork. `nil` when the asset isn't bundled — then we
    /// just centre in the upper area so the fallback still looks deliberate.
    let artwork: CGSize?
    let center: UnitPoint
    let widthFraction: CGFloat
    @ViewBuilder let content: Content

    var body: some View {
        GeometryReader { geo in
            let rect = drawnRect(in: geo.size)
            content
                .frame(width: rect.width * widthFraction,
                       height: rect.width * widthFraction)
                .position(
                    x: rect.minX + rect.width * center.x,
                    y: rect.minY + rect.height * center.y
                )
        }
        .ignoresSafeArea()
    }

    /// The rect the artwork actually occupies once `scaledToFill` has had its way.
    private func drawnRect(in container: CGSize) -> CGRect {
        guard let art = artwork, art.width > 0, art.height > 0 else {
            // No artwork: pretend it exactly fills, so `center` still means something.
            return CGRect(origin: .zero, size: container)
        }
        let scale = max(container.width / art.width, container.height / art.height)
        let size = CGSize(width: art.width * scale, height: art.height * scale)
        return CGRect(
            x: (container.width - size.width) / 2,
            y: (container.height - size.height) / 2,
            width: size.width,
            height: size.height
        )
    }
}
