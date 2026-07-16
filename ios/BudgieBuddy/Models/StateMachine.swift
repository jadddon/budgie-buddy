import Foundation

/// Faithful port of `device/inference.py`'s `StateMachine`.
///
/// Every constant below was tuned empirically against a real budgie on the Pi.
/// Do not "clean up" the rules — in particular:
///
///  * `ACTIVE_PRIORITY` is a **strict priority order**, not an argmax. If
///    `angry` clears its threshold it wins even when `beak-grind` is more
///    probable. `beak-grind` is the passive/background state; an actively
///    vocalising bird is the information-bearing signal.
///  * Silent windows deliberately do NOT feed the smoothing buffer, so the EMA
///    decays across gaps instead of bridging them.
///
/// Parity with the Python original is enforced by `StateMachineTests` against
/// `golden.json`, which is generated from real audio by
/// `tools/make_golden_fixtures.py`.
struct StateMachineConfig: Sendable {
    var smoothingN = 3
    var alertWindowN = 10
    var alertPersist: TimeInterval = 5.0
    var alertMinOccurrences = 1  // Min times each mood must appear for alert

    /// When a single raw prediction is this confident about an active class,
    /// bypass smoothing entirely. Catches short outbursts the EMA would
    /// otherwise average into invisibility.
    var rawOverrideN = 1
    var rawOverrideConf: Float = 0.90

    /// Angry events are brief; hold the face so it actually registers visually.
    var angryPersist: TimeInterval = 6.0

    /// Earlier entries win. Angry beats everything it's above threshold for.
    var activePriority: [BudgieMood] = [.angry, .contactCall, .chatter]

    var thresholds: [BudgieMood: Float] = [
        .angry: 0.40,       // very sensitive — angry should win whenever it shows at all
        .beakGrind: 0.65,
        .chatter: 0.65,     // raised so chatter doesn't preempt a borderline angry
        .contactCall: 0.65,
    ]

    /// Moods allowed to display. A disabled mood is skipped everywhere it could be
    /// chosen and the selection falls through to the next candidate — ultimately
    /// `quiet`, which is why `quiet` is always considered enabled regardless of
    /// what's in this set.
    var enabled: Set<BudgieMood> = Set(BudgieMood.allCases)

    func isEnabled(_ mood: BudgieMood) -> Bool {
        mood == .quiet || enabled.contains(mood)
    }

    static let `default` = StateMachineConfig()

    /// Sensitivity presets. The Pi shipped with `.default`, which accepts more
    /// false-positive angry readings in exchange for never missing a real one.
    /// That trade-off is noisier once moods are logged to a timeline, so the app
    /// lets the owner dial it back.
    static func withAngryThreshold(_ t: Float) -> StateMachineConfig {
        var c = StateMachineConfig()
        c.thresholds[.angry] = t
        return c
    }
}

final class StateMachine {
    private let config: StateMachineConfig

    private var recentProbs: [[Float]] = []              // maxlen smoothingN
    private var recentPredictions: [BudgieMood] = []     // maxlen alertWindowN
    private var recentRaw: [(mood: BudgieMood, conf: Float)] = []  // maxlen rawOverrideN

    private var lastAlertTime: TimeInterval = -1e9
    private var lastAngryTime: TimeInterval = -1e9

    /// Class order as it comes out of the classifier (from classifier.json).
    private let classes: [BudgieMood]

    private(set) var lastSmoothed: [Float]?

    init(classes: [BudgieMood], config: StateMachineConfig = .default) {
        self.classes = classes
        self.config = config
    }

    /// One hop of the live loop.
    /// - Parameters:
    ///   - raw: top class from the classifier, or `nil` if VAD said the window was silent.
    ///   - probs: class probabilities in `classes` order, or `nil` when silent.
    ///   - now: seconds; `Date.timeIntervalSinceReferenceDate` live, or a synthetic offset when replaying.
    /// - Returns: the mood to *display*, which is not always the mood just classified.
    func update(raw: BudgieMood?, probs: [Float]?, now: TimeInterval) -> BudgieMood {
        let chosen: BudgieMood

        if let probs, let raw {
            append(&recentProbs, probs, max: config.smoothingN)
            append(&recentRaw, (raw, probs.max() ?? 0), max: config.rawOverrideN)

            let smoothed = mean(recentProbs)
            lastSmoothed = smoothed
            // Raw override bypasses smoothing but still feeds it, so the EMA is
            // correctly populated for the windows that don't override.
            chosen = rawOverride() ?? strictPick(smoothed)
        } else {
            // Silent window. Don't pollute the smoothing buffer, and clear the
            // override deque so we never bridge an override across a silence gap.
            recentRaw.removeAll()
            chosen = .quiet
        }

        append(&recentPredictions, chosen, max: config.alertWindowN)

        if chosen == .angry { lastAngryTime = now }

        let chatterCount = recentPredictions.filter { $0 == .chatter }.count
        let angryCount = recentPredictions.filter { $0 == .angry }.count
        if chatterCount >= config.alertMinOccurrences && angryCount >= config.alertMinOccurrences {
            lastAlertTime = now
        }

        // Display priority, highest first:
        //   alert  — chatter + angry seen close together
        //   angry  — sticky, bird was angry recently
        //   chosen — whatever this window actually says
        //
        // Each is gated on being enabled. In practice a disabled mood can't reach
        // its persist window anyway (it's never `chosen`, so its timestamp never
        // updates), but gating the display too keeps the rule honest if the config
        // changes mid-run.
        if config.isEnabled(.alert), now - lastAlertTime < config.alertPersist { return .alert }
        if config.isEnabled(.angry), now - lastAngryTime < config.angryPersist { return .angry }
        return chosen
    }

    // MARK: - Rules

    /// Active class if the last N raw predictions all agree at very high confidence.
    private func rawOverride() -> BudgieMood? {
        guard recentRaw.count >= config.rawOverrideN, let first = recentRaw.first else { return nil }
        guard config.activePriority.contains(first.mood) else { return nil }
        guard config.isEnabled(first.mood) else { return nil }
        guard recentRaw.allSatisfy({ $0.mood == first.mood }) else { return nil }
        guard recentRaw.allSatisfy({ $0.conf >= config.rawOverrideConf }) else { return nil }
        return first.mood
    }

    /// Strict active-class override, then fall back to plain argmax-with-threshold.
    /// Disabled moods are skipped at every step, so selection falls through to the
    /// next candidate the owner still wants to see (or `quiet`).
    private func strictPick(_ smoothed: [Float]) -> BudgieMood {
        var byClass: [BudgieMood: Float] = [:]
        for (mood, p) in zip(classes, smoothed) { byClass[mood] = p }

        // First enabled active class above ITS OWN threshold wins, regardless of
        // who's more probable. This is the whole point — see the type doc.
        for mood in config.activePriority where config.isEnabled(mood) {
            if let p = byClass[mood], let t = config.thresholds[mood], p >= t {
                return mood
            }
        }

        // No active class qualified — let beak-grind (or anything else enabled)
        // show if it's the most confident and clears its own bar.
        let candidates = byClass.filter { config.isEnabled($0.key) }
        guard let top = candidates.max(by: { $0.value < $1.value }) else { return .quiet }
        if let t = config.thresholds[top.key], top.value >= t { return top.key }
        return .quiet
    }

    // MARK: - Small helpers

    private func append<T>(_ buf: inout [T], _ item: T, max n: Int) {
        buf.append(item)
        if buf.count > n { buf.removeFirst(buf.count - n) }
    }

    private func mean(_ rows: [[Float]]) -> [Float] {
        guard let width = rows.first?.count, !rows.isEmpty else { return [] }
        var out = [Float](repeating: 0, count: width)
        for row in rows {
            for i in 0..<width { out[i] += row[i] }
        }
        let n = Float(rows.count)
        for i in 0..<width { out[i] /= n }
        return out
    }
}
