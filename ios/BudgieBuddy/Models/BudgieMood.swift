import SwiftUI

/// The six states Budgie Buddy can display.
///
/// Four of these (`angry`, `beakGrind`, `chatter`, `contactCall`) are real
/// classes the model predicts. `quiet` is what we show when the VAD says the
/// room is silent, and `alert` is a *temporal* pattern (chatter + angry close
/// together), not a model output — see `StateMachine`.
///
/// The raw values match the class strings in `models/classifier.npz` exactly,
/// so `BudgieMood(modelClass:)` can round-trip straight from the classifier.
enum BudgieMood: String, CaseIterable, Codable, Identifiable, Sendable {
    case quiet = "quiet"
    case chatter = "chatter"
    case contactCall = "contact-call"
    case beakGrind = "beak-grind"
    case angry = "angry"
    case alert = "alert"

    var id: String { rawValue }

    /// The four classes the model actually predicts (excludes quiet/alert).
    static let modelClasses: [BudgieMood] = [.angry, .beakGrind, .chatter, .contactCall]

    /// Moods the owner can switch off in Settings, in the order they're shown.
    /// `quiet` is the neutral fallback and can never be disabled — if everything
    /// else is off, the bird simply reads as quiet.
    /// Note: beakGrind removed from UI as it's too quiet to reliably detect
    static let toggleable: [BudgieMood] = [.angry, .alert, .contactCall, .chatter]

    /// Whether this mood has a sensitivity threshold the owner can tune. The four
    /// model classes do, plus `alert` which has a sensitivity for its temporal pattern.
    /// Only `quiet` lacks a slider as it's just the fallback.
    var hasSensitivity: Bool { self != .quiet }

    init?(modelClass: String) {
        self.init(rawValue: modelClass)
    }

    /// Same emoji the Pi rendered to the ST7789 panel — see device/render_faces.py.
    var emoji: String {
        switch self {
        case .quiet: "🤐"
        case .chatter: "😊"
        case .beakGrind: "😌"
        case .contactCall: "🤗"
        case .angry: "😡"
        case .alert: "😳"
        }
    }

    /// The face as a bundled image, rasterised from Apple Color Emoji by
    /// `tools/render_ios_faces.py`.
    ///
    /// We don't just draw `Text(emoji)` because that depends on the system emoji
    /// font, which isn't always there — the iOS Simulator ships without Apple
    /// Color Emoji and renders every face as a "?" box. Bundling the glyphs makes
    /// the faces identical everywhere, and identical to the ones the plush showed.
    @ViewBuilder
    var faceImage: some View {
        if let ui = UIImage(named: rawValue) {
            Image(uiImage: ui)
                .resizable()
                .scaledToFit()
        } else {
            // Should never happen, but a missing asset shouldn't mean a blank screen.
            GeometryReader { geo in
                Text(emoji)
                    .font(.system(size: geo.size.height * 0.85))
                    .frame(width: geo.size.width, height: geo.size.height)
            }
        }
    }

    var title: String {
        switch self {
        case .quiet: "Quiet"
        case .chatter: "Chattering"
        case .contactCall: "Contact Call"
        case .beakGrind: "Beak Grinding"
        case .angry: "Angry"
        case .alert: "Alert"
        }
    }

    /// One-liner shown under the live face.
    var tagline: String {
        switch self {
        case .quiet: "All calm right now"
        case .chatter: "Happy and content"
        case .contactCall: "Calling out for you"
        case .beakGrind: "Totally relaxed"
        case .angry: "Something's upsetting them"
        case .alert: "Worked up about something"
        }
    }

    var tint: Color {
        switch self {
        case .quiet: Color(red: 0.55, green: 0.58, blue: 0.65)
        case .chatter: Color(red: 0.30, green: 0.72, blue: 0.45)
        case .contactCall: Color(red: 0.25, green: 0.60, blue: 0.90)
        case .beakGrind: Color(red: 0.55, green: 0.45, blue: 0.85)
        case .angry: Color(red: 0.90, green: 0.35, blue: 0.30)
        case .alert: Color(red: 0.95, green: 0.65, blue: 0.20)
        }
    }

    /// Darker tint for text. `tint` is tuned for fills (bars, borders) and is too
    /// light to read as a heading against the warm artwork backdrop.
    /// (Hand-picked rather than `Color.mix`, which is iOS 18+.)
    var tintDeep: Color {
        switch self {
        case .quiet: Color(red: 0.32, green: 0.35, blue: 0.42)
        case .chatter: Color(red: 0.13, green: 0.44, blue: 0.26)
        case .contactCall: Color(red: 0.10, green: 0.35, blue: 0.58)
        case .beakGrind: Color(red: 0.33, green: 0.25, blue: 0.58)
        case .angry: Color(red: 0.62, green: 0.15, blue: 0.11)
        case .alert: Color(red: 0.60, green: 0.38, blue: 0.05)
        }
    }

    // MARK: - The mood guide
    //
    // Plain-language aviculture context so the owner knows what they're looking
    // at. Not veterinary advice — MoodGuideView shows a disclaimer.

    /// What the bird is actually doing to make this sound.
    var whatItSoundsLike: String {
        switch self {
        case .quiet:
            "No vocalising at all — just ambient room noise."
        case .chatter:
            "A rambling, musical warble. Clicks, whistles, squeaks, and often bits of mimicked speech or household sounds, strung together with no urgency."
        case .contactCall:
            "A single loud, sharp, piercing chirp — repeated, with pauses in between as if waiting for a reply."
        case .beakGrind:
            "A soft, dry, scratchy grinding or clicking — like a tiny zipper. Very quiet; you usually only hear it when the room is still."
        case .angry:
            "Harsh, abrasive squawking or a rapid scolding chatter. Sometimes hissing. Loud, sudden, and clearly not musical."
        case .alert:
            "Vocal and unsettled — swinging between happy chatter and sharp scolding within a few seconds."
        }
    }

    /// What it means about how the bird feels.
    var whatItMeans: String {
        switch self {
        case .quiet:
            "Perfectly normal for much of the day — budgies nap, eat, and preen in silence. Nothing to read into on its own."
        case .chatter:
            "Your budgie is happy. Chattering is what a relaxed, secure, well-adjusted bird does when it has nothing to worry about. It's the single best sign that they feel at home."
        case .contactCall:
            "\"Where are you?\" In the wild this is how a budgie keeps track of its flock — and you are the flock. It isn't distress, but they want to know you're nearby."
        case .beakGrind:
            "The budgie equivalent of a cat's purr. They grind their beak as they settle down to sleep, and they only ever do it when they feel completely safe. Hearing it is a compliment."
        case .angry:
            "Something is genuinely bothering them — they're annoyed, startled, or defending their space. Budgies are not subtle about this."
        case .alert:
            "Something in the room has them stirred up. Not necessarily bad — this often just means excitement or a change they haven't decided about yet."
        }
    }

    /// What, if anything, the owner should do.
    var whatToDo: String? {
        switch self {
        case .quiet:
            "Nothing. But if your budgie is unusually silent for a long stretch when they'd normally be chatty, keep an eye on them — birds instinctively hide illness, so a sudden drop in noise is worth noticing."
        case .chatter:
            "Nothing at all. Enjoy it — maybe chat back, they often like the call and response."
        case .contactCall:
            "Answer them. A whistle back, or just talking from the next room, usually settles them right down. Persistent, escalating calling often just means they're lonely and would like company."
        case .beakGrind:
            "Leave them be — they're drifting off. Keep the room calm."
        case .angry:
            "Look for the cause: a new object near the cage, a cat or dog in view, a hand in their space, cage-mate friction, or being crowded while eating. Give them room and let them reset."
        case .alert:
            "Have a look around for whatever changed. Usually it passes on its own once they've decided the new thing isn't a threat."
        }
    }
}
