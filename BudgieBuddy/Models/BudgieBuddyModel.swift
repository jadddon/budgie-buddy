import Foundation
import SwiftUI

/// Owner-tunable settings for a single mood.
struct MoodTuning: Codable, Equatable, Sendable {
    /// Whether the mood is allowed to display at all.
    var enabled: Bool
    /// Detection threshold, lower = more sensitive. For model classes, this is the
    /// confidence threshold. For `alert`, it controls how many occurrences are needed.
    var threshold: Float
}

/// Classifier + state machine, living off the main actor.
///
/// Deliberately NOT `@MainActor`: it's driven from the audio/inference queue.
/// All access is confined to a single serial queue owned by `BudgieBuddyModel`,
/// which is what makes the `@unchecked Sendable` honest.
private final class InferencePipeline: @unchecked Sendable {
    let classifier: Classifier
    private var stateMachine: StateMachine
    private var birdGate: Float

    struct Output {
        let displayed: BudgieMood
        let probs: [Float]?
        let birdConfidence: Float
    }

    init(classifier: Classifier, config: StateMachineConfig, birdGate: Float) {
        self.classifier = classifier
        self.birdGate = birdGate
        self.stateMachine = StateMachine(classes: classifier.classes, config: config)
    }

    /// Changing sensitivity resets the state machine — its smoothing buffer was
    /// built under the old thresholds and would otherwise leak across the change.
    func reconfigure(config: StateMachineConfig, birdGate: Float) {
        self.birdGate = birdGate
        self.stateMachine = StateMachine(classes: classifier.classes, config: config)
    }

    func process(window: [Float], active: Bool, now: TimeInterval) -> Output {
        var raw: BudgieMood?
        var probs: [Float]?
        var bird: Float = 0

        if active, let reading = try? classifier.predict(window: window) {
            bird = reading.birdConfidence

            // The bird gate. YAMNet's head has no "not a bird" class, so without
            // this a passing truck gets forced into one of four budgie moods —
            // and the one it lands on is often angry.
            //
            // Only ACTIVE moods are gated. Beak-grind is exempt on purpose: it's a
            // quiet, scratchy, non-vocal sound that YAMNet scores at ~0.006 bird-ness
            // (measured across the training clips in tools/check_bird_gate.py), so
            // gating it would suppress it entirely. A false beak-grind reads as
            // "your bird is relaxed" — harmless. A false angry is the one that ruins it.
            let isActiveMood = StateMachineConfig.default.activePriority.contains(reading.top)
            if !(isActiveMood && reading.birdConfidence < birdGate) {
                raw = reading.top
                probs = reading.probs
            }
        }

        let displayed = stateMachine.update(raw: raw, probs: probs, now: now)
        return Output(displayed: displayed, probs: probs, birdConfidence: bird)
    }
}

/// The live loop: mic -> VAD -> YAMNet -> logistic head -> state machine -> UI + history.
///
/// This is the whole of `device.py`, minus every line that existed to fight the
/// Pi's hardware.
@MainActor
@Observable
final class BudgieBuddyModel {

    enum Status: Equatable {
        case idle
        case starting
        case listening
        case permissionDenied
        case failed(String)
    }

    // MARK: - Published state

    private(set) var mood: BudgieMood = .quiet
    private(set) var status: Status = .idle
    private(set) var level: Float = 0            // 0...1 mic meter
    private(set) var lastProbs: [Float]?         // debug readout
    private(set) var lastBirdConfidence: Float = 0

    let history = MoodHistory()

    /// Per-mood tuning: whether each mood is shown at all, and (for the four model
    /// classes) how sensitive its detection is. Persisted as JSON. Mutate only
    /// through `setEnabled`/`setThreshold` so persistence and the live pipeline
    /// stay in sync.
    private(set) var tuning: [BudgieMood: MoodTuning]

    /// Minimum YAMNet bird-ness before an *active* mood is believed.
    var birdGate: Float {
        didSet {
            UserDefaults.standard.set(birdGate, forKey: Keys.birdGate)
            reconfigure()
        }
    }

    private enum Keys {
        static let tuning = "moodTuning"
        static let birdGate = "birdGate"
        static let legacyAngryThreshold = "angryThreshold"  // pre-per-mood builds
    }

    // MARK: - Pipeline

    private var pipeline: InferencePipeline?
    private var listener: AudioListener?

    /// Everything touching `pipeline` runs here, serially. That's the whole
    /// concurrency story: audio in, one hop at a time, results marshalled to main.
    private let inferenceQueue = DispatchQueue(label: "budgie.inference", qos: .userInitiated)

    init() {
        let d = UserDefaults.standard
        self.birdGate = d.object(forKey: Keys.birdGate) as? Float ?? 0.02
        self.tuning = Self.loadTuning(from: d)
    }

    // MARK: - Tuning access

    func isEnabled(_ mood: BudgieMood) -> Bool { tuning[mood]?.enabled ?? true }

    /// Detection threshold for a model class (lower = more sensitive). Falls back
    /// to the tuned default for moods without a stored value.
    func threshold(for mood: BudgieMood) -> Float {
        tuning[mood]?.threshold ?? Self.defaultTuning(mood).threshold
    }

    func setEnabled(_ mood: BudgieMood, _ on: Bool) {
        tuning[mood, default: Self.defaultTuning(mood)].enabled = on
        persistTuning()
        reconfigure()
    }

    func setThreshold(_ mood: BudgieMood, _ value: Float) {
        tuning[mood, default: Self.defaultTuning(mood)].threshold = value
        persistTuning()
        reconfigure()
    }

    /// The state-machine config assembled from current tuning.
    private func makeConfig() -> StateMachineConfig {
        var c = StateMachineConfig()
        for mood in BudgieMood.modelClasses {
            c.thresholds[mood] = threshold(for: mood)
        }
        
        // Alert sensitivity: convert threshold (0.25-0.75) to min occurrences (3-1)
        // Lower threshold = more sensitive = fewer occurrences needed
        let alertThreshold = threshold(for: .alert)
        c.alertMinOccurrences = Int(1 + (alertThreshold - 0.25) * 4)  // 1-3 range
        
        var enabled = Set(BudgieMood.toggleable.filter { isEnabled($0) })
        enabled.insert(.quiet)  // never disable the neutral fallback
        c.enabled = enabled
        return c
    }

    private func persistTuning() {
        let byName = Dictionary(uniqueKeysWithValues: tuning.map { ($0.key.rawValue, $0.value) })
        if let data = try? JSONEncoder().encode(byName) {
            UserDefaults.standard.set(data, forKey: Keys.tuning)
        }
    }

    private static func defaultTuning(_ mood: BudgieMood) -> MoodTuning {
        let defaultThreshold: Float = mood == .alert ? 0.50 : (StateMachineConfig.default.thresholds[mood] ?? 0.65)
        return MoodTuning(enabled: true, threshold: defaultThreshold)
    }

    private static func loadTuning(from d: UserDefaults) -> [BudgieMood: MoodTuning] {
        var result: [BudgieMood: MoodTuning] = [:]
        for mood in BudgieMood.toggleable { result[mood] = defaultTuning(mood) }

        // Restore saved values on top of the defaults.
        if let data = d.data(forKey: Keys.tuning),
           let byName = try? JSONDecoder().decode([String: MoodTuning].self, from: data) {
            for (name, t) in byName {
                if let mood = BudgieMood(rawValue: name) { result[mood] = t }
            }
        } else if let legacy = d.object(forKey: Keys.legacyAngryThreshold) as? Float {
            // Migrate the single angry slider from earlier TestFlight builds.
            result[.angry]?.threshold = legacy
        }
        return result
    }

    // MARK: - Lifecycle

    func start() async {
        guard status != .listening, status != .starting else { return }
        status = .starting

        guard await AudioListener.requestPermission() else {
            status = .permissionDenied
            return
        }

        do {
            let classifier = try Classifier()
            let pipe = InferencePipeline(classifier: classifier,
                                         config: makeConfig(),
                                         birdGate: birdGate)
            pipeline = pipe

            let mic = AudioListener(trainedVADThreshold: classifier.trainedVADThreshold)

            mic.onLevel = { [weak self] lvl in
                Task { @MainActor [weak self] in self?.level = lvl }
            }

            mic.onWindow = { [weak self] window, active in
                guard let self else { return }
                let now = Date()
                self.inferenceQueue.async {
                    let out = pipe.process(window: window,
                                           active: active,
                                           now: now.timeIntervalSinceReferenceDate)
                    Task { @MainActor [weak self] in
                        self?.apply(out, at: now)
                    }
                }
            }

            try mic.start()
            listener = mic
            status = .listening
        } catch {
            status = .failed(error.localizedDescription)
        }
    }

    func stop() {
        listener?.stop()
        listener = nil
        pipeline = nil
        status = .idle
        level = 0
    }

    private func apply(_ out: InferencePipeline.Output, at date: Date) {
        lastProbs = out.probs
        lastBirdConfidence = out.birdConfidence
        mood = out.displayed
        history.record(out.displayed, at: date)
    }

    private func reconfigure() {
        guard let pipeline else { return }
        let (config, g) = (makeConfig(), birdGate)
        inferenceQueue.async { pipeline.reconfigure(config: config, birdGate: g) }
    }
}
