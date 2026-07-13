import Foundation
import SwiftUI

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

    init(classifier: Classifier, angryThreshold: Float, birdGate: Float) {
        self.classifier = classifier
        self.birdGate = birdGate
        self.stateMachine = StateMachine(
            classes: classifier.classes,
            config: .withAngryThreshold(angryThreshold)
        )
    }

    /// Changing sensitivity resets the state machine — its smoothing buffer was
    /// built under the old thresholds and would otherwise leak across the change.
    func reconfigure(angryThreshold: Float, birdGate: Float) {
        self.birdGate = birdGate
        self.stateMachine = StateMachine(
            classes: classifier.classes,
            config: .withAngryThreshold(angryThreshold)
        )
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

    /// Angry sensitivity. The Pi shipped at 0.40 — deliberately trigger-happy, on
    /// the reasoning that missing a real angry moment was worse than a few false
    /// ones. That trade-off gets noisier once every reading lands in a timeline,
    /// so it's exposed to the owner.
    var angryThreshold: Float {
        didSet {
            UserDefaults.standard.set(angryThreshold, forKey: Keys.angryThreshold)
            reconfigure()
        }
    }

    /// Minimum YAMNet bird-ness before an *active* mood is believed.
    var birdGate: Float {
        didSet {
            UserDefaults.standard.set(birdGate, forKey: Keys.birdGate)
            reconfigure()
        }
    }

    private enum Keys {
        static let angryThreshold = "angryThreshold"
        static let birdGate = "birdGate"
    }

    // MARK: - Pipeline

    private var pipeline: InferencePipeline?
    private var listener: AudioListener?

    /// Everything touching `pipeline` runs here, serially. That's the whole
    /// concurrency story: audio in, one hop at a time, results marshalled to main.
    private let inferenceQueue = DispatchQueue(label: "budgie.inference", qos: .userInitiated)

    init() {
        let d = UserDefaults.standard
        self.angryThreshold = d.object(forKey: Keys.angryThreshold) as? Float ?? 0.40
        self.birdGate = d.object(forKey: Keys.birdGate) as? Float ?? 0.02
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
                                         angryThreshold: angryThreshold,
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
        let (a, g) = (angryThreshold, birdGate)
        inferenceQueue.async { pipeline.reconfigure(angryThreshold: a, birdGate: g) }
    }
}
