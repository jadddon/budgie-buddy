import CoreML
import Foundation

/// YAMNet (Core ML) + the logistic-regression head from `models/classifier.npz`.
///
/// The head stays here in Swift rather than being baked into the .mlpackage so
/// it can be retrained on one specific bird later without reconverting YAMNet.
/// It's a 4x1024 matmul — the cost is irrelevant.
///
/// Numerical parity with the Python pipeline is verified by
/// `tools/convert_yamnet_coreml.py` (max prob delta 0.000000).
final class Classifier {

    struct Reading {
        /// Class probabilities, in `classes` order.
        let probs: [Float]
        /// Top class by probability.
        let top: BudgieMood
        /// Max score across YAMNet's own bird classes: "is this even a bird?"
        let birdConfidence: Float
    }

    enum Failure: Error, LocalizedError {
        case missingResource(String)

        var errorDescription: String? {
            switch self {
            case .missingResource(let r): "Missing bundled resource: \(r)"
            }
        }
    }

    let classes: [BudgieMood]
    /// RMS floor from training. Only a *starting point* on iPhone — the mic has
    /// very different gain from the Pi's I2S board, so `AudioListener` adapts it
    /// to the actual room. See `VoiceActivityDetector`.
    let trainedVADThreshold: Float

    private let model: MLModel
    private let weights: [[Float]]   // (4, 1024)
    private let bias: [Float]        // (4)
    private let birdIndices: [Int]

    init() throws {
        // Xcode compiles the bundled .mlpackage to .mlmodelc at build time.
        guard let modelURL = Bundle.main.url(forResource: "YAMNetEmbedding", withExtension: "mlmodelc") else {
            throw Failure.missingResource("YAMNetEmbedding.mlmodelc")
        }
        let config = MLModelConfiguration()
        config.computeUnits = .all  // Neural Engine / GPU when available
        self.model = try MLModel(contentsOf: modelURL, configuration: config)

        guard let clfURL = Bundle.main.url(forResource: "classifier", withExtension: "json") else {
            throw Failure.missingResource("classifier.json")
        }
        let clf = try JSONDecoder().decode(ClassifierData.self, from: Data(contentsOf: clfURL))
        self.weights = clf.weights
        self.bias = clf.bias
        self.trainedVADThreshold = clf.vad_threshold
        self.classes = clf.classes.compactMap(BudgieMood.init(modelClass:))
        precondition(self.classes.count == clf.classes.count,
                     "classifier.json has a class name BudgieMood doesn't know: \(clf.classes)")

        guard let birdURL = Bundle.main.url(forResource: "yamnet_bird_classes", withExtension: "json") else {
            throw Failure.missingResource("yamnet_bird_classes.json")
        }
        self.birdIndices = try JSONDecoder().decode(BirdData.self, from: Data(contentsOf: birdURL)).indices
    }

    /// - Parameter window: exactly 48000 float32 samples (3s @ 16kHz), in [-1, 1].
    func predict(window: [Float]) throws -> Reading {
        precondition(window.count == AudioFormat.windowSamples,
                     "expected \(AudioFormat.windowSamples) samples, got \(window.count)")

        let input = try MLMultiArray(shape: [NSNumber(value: AudioFormat.windowSamples)],
                                     dataType: .float32)
        let ptr = input.dataPointer.bindMemory(to: Float.self, capacity: window.count)
        window.withUnsafeBufferPointer { ptr.update(from: $0.baseAddress!, count: window.count) }

        let out = try model.prediction(
            from: MLDictionaryFeatureProvider(dictionary: ["waveform": MLFeatureValue(multiArray: input)])
        )

        guard let embedding = out.featureValue(for: "embedding")?.multiArrayValue,
              let scores = out.featureValue(for: "scores")?.multiArrayValue else {
            throw Failure.missingResource("model outputs 'embedding' / 'scores'")
        }

        // Logistic regression head: softmax(W @ e + b), same as inference_worker.py.
        let e = embedding.toFloatArray()
        var logits = [Float](repeating: 0, count: weights.count)
        for i in 0..<weights.count {
            var acc: Float = 0
            let row = weights[i]
            for j in 0..<row.count { acc += row[j] * e[j] }
            logits[i] = acc + bias[i]
        }
        let probs = softmax(logits)

        let s = scores.toFloatArray()
        let birdConfidence = birdIndices.reduce(Float(0)) { max($0, s[$1]) }

        let topIdx = probs.indices.max(by: { probs[$0] < probs[$1] }) ?? 0
        return Reading(probs: probs, top: classes[topIdx], birdConfidence: birdConfidence)
    }

    private func softmax(_ x: [Float]) -> [Float] {
        let m = x.max() ?? 0
        let e = x.map { expf($0 - m) }
        let sum = e.reduce(0, +)
        return sum > 0 ? e.map { $0 / sum } : e
    }

    // MARK: - Bundled JSON shapes

    private struct ClassifierData: Decodable {
        let classes: [String]
        let weights: [[Float]]
        let bias: [Float]
        let vad_threshold: Float
    }

    private struct BirdData: Decodable {
        let indices: [Int]
    }
}

private extension MLMultiArray {
    func toFloatArray() -> [Float] {
        let p = dataPointer.bindMemory(to: Float.self, capacity: count)
        return Array(UnsafeBufferPointer(start: p, count: count))
    }
}
