import AVFoundation
import Foundation

enum AudioFormat {
    static let sampleRate: Double = 16_000
    static let windowSeconds: Double = 3.0
    static let hopSeconds: Double = 1.0
    static let windowSamples = Int(sampleRate * windowSeconds)  // 48000
    static let hopSamples = Int(sampleRate * hopSeconds)        // 16000
}

/// Same rule as `is_active()` in device/inference.py: a window is active when at
/// least 30% of its 30ms frames exceed an RMS threshold.
///
/// The one thing that CAN'T carry over from the Pi is the threshold itself. The
/// trained value (0.000946) came from the training clips and the Pi's I2S board;
/// an iPhone mic runs a completely different gain structure and would sit above
/// it in any normal room, so every window would read "active" and — because the
/// classifier head has no "silence" class — room noise would be forced into one
/// of the four moods.
///
/// So we track the room's actual noise floor and set the threshold above it.
struct VoiceActivityDetector {
    /// Frames quieter than this fraction of recent peaks count as floor.
    private static let frameSeconds = 0.030
    private static let activeFraction: Float = 0.30

    /// How far above the measured noise floor a frame must sit to count.
    var floorMultiplier: Float = 3.0

    /// Never go below the trained value — it's the physical floor of the model.
    var minimumThreshold: Float

    private var floorEstimate: Float
    private var calibrated = false

    init(trainedThreshold: Float) {
        self.minimumThreshold = trainedThreshold
        self.floorEstimate = trainedThreshold
    }

    var effectiveThreshold: Float {
        max(minimumThreshold, floorEstimate * floorMultiplier)
    }

    /// Returns whether the window is active, updating the noise-floor estimate.
    mutating func isActive(_ window: [Float]) -> Bool {
        let frameLen = Int(AudioFormat.sampleRate * Self.frameSeconds)  // 480
        let nFrames = window.count / frameLen
        guard nFrames > 0 else { return false }

        var rms = [Float](repeating: 0, count: nFrames)
        for f in 0..<nFrames {
            var acc: Float = 0
            let base = f * frameLen
            for i in 0..<frameLen {
                let s = window[base + i]
                acc += s * s
            }
            rms[f] = sqrtf(acc / Float(frameLen))
        }

        // The noise floor is the quiet part of the window. Use a low percentile
        // rather than the min, so one silent sample doesn't drag it to zero.
        let sorted = rms.sorted()
        let p20 = sorted[max(0, Int(Float(nFrames) * 0.20))]

        if !calibrated {
            floorEstimate = p20
            calibrated = true
        } else {
            // Track quickly downward (room got quiet), slowly upward (don't let a
            // long vocalisation train the floor up onto the bird itself).
            let alpha: Float = p20 < floorEstimate ? 0.30 : 0.02
            floorEstimate += alpha * (p20 - floorEstimate)
        }

        let t = effectiveThreshold
        let activeCount = rms.reduce(into: Float(0)) { $0 += ($1 > t) ? 1 : 0 }
        return activeCount / Float(nFrames) >= Self.activeFraction
    }
}

/// Microphone -> 16kHz mono -> rolling 3s window, emitted once per second.
///
/// On the Pi this needed a separate process, a 3.5-second mic pause around every
/// display write, and a kernel SPI buffer tweak (see project memory). On iOS it's
/// one tap on one engine. The entire class of bug is gone.
final class AudioListener {

    /// Called on a background queue, once per hop, with exactly 48000 samples.
    var onWindow: (([Float], Bool) -> Void)?

    /// Called on a background queue with the current input level (0...1) for the UI meter.
    var onLevel: ((Float) -> Void)?

    private let engine = AVAudioEngine()
    private var converter: AVAudioConverter?
    private var ring = [Float]()
    private var samplesSinceLastHop = 0
    private var vad: VoiceActivityDetector
    private let queue = DispatchQueue(label: "budgie.audio", qos: .userInitiated)

    private(set) var isRunning = false

    init(trainedVADThreshold: Float) {
        self.vad = VoiceActivityDetector(trainedThreshold: trainedVADThreshold)
        ring.reserveCapacity(AudioFormat.windowSamples * 2)
    }

    var effectiveVADThreshold: Float { vad.effectiveThreshold }

    static func requestPermission() async -> Bool {
        await withCheckedContinuation { cont in
            AVAudioApplication.requestRecordPermission { cont.resume(returning: $0) }
        }
    }

    func start() throws {
        guard !isRunning else { return }

        let session = AVAudioSession.sharedInstance()
        // .measurement disables AGC and most input processing, so levels stay
        // comparable window to window instead of the OS quietly riding the gain.
        try session.setCategory(.record, mode: .measurement, options: [])
        try session.setActive(true)

        let input = engine.inputNode
        let inputFormat = input.outputFormat(forBus: 0)

        guard let target = AVAudioFormat(commonFormat: .pcmFormatFloat32,
                                         sampleRate: AudioFormat.sampleRate,
                                         channels: 1,
                                         interleaved: false) else {
            throw NSError(domain: "budgie.audio", code: 1,
                          userInfo: [NSLocalizedDescriptionKey: "could not build 16kHz mono format"])
        }
        converter = AVAudioConverter(from: inputFormat, to: target)

        input.installTap(onBus: 0, bufferSize: 4096, format: inputFormat) { [weak self] buffer, _ in
            self?.queue.async { self?.ingest(buffer, target: target) }
        }

        engine.prepare()
        try engine.start()
        isRunning = true
    }

    func stop() {
        guard isRunning else { return }
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        try? AVAudioSession.sharedInstance().setActive(false, options: [.notifyOthersOnDeactivation])
        ring.removeAll(keepingCapacity: true)
        samplesSinceLastHop = 0
        isRunning = false
    }

    // MARK: - Private

    private func ingest(_ buffer: AVAudioPCMBuffer, target: AVAudioFormat) {
        guard let converter else { return }

        // Resample whatever the hardware gave us (usually 48kHz) down to 16kHz.
        let ratio = target.sampleRate / buffer.format.sampleRate
        let capacity = AVAudioFrameCount(Double(buffer.frameLength) * ratio) + 1024
        guard let out = AVAudioPCMBuffer(pcmFormat: target, frameCapacity: capacity) else { return }

        var supplied = false
        var error: NSError?
        converter.convert(to: out, error: &error) { _, status in
            if supplied {
                status.pointee = .noDataNow
                return nil
            }
            supplied = true
            status.pointee = .haveData
            return buffer
        }
        guard error == nil, out.frameLength > 0, let chan = out.floatChannelData else { return }

        let new = Array(UnsafeBufferPointer(start: chan[0], count: Int(out.frameLength)))
        ring.append(contentsOf: new)
        samplesSinceLastHop += new.count

        // Report level for the UI meter regardless of hop timing.
        if let onLevel, !new.isEmpty {
            var acc: Float = 0
            for s in new { acc += s * s }
            onLevel(min(1.0, sqrtf(acc / Float(new.count)) * 12))
        }

        // Keep only the trailing 3 seconds.
        if ring.count > AudioFormat.windowSamples {
            ring.removeFirst(ring.count - AudioFormat.windowSamples)
        }

        // Emit once per second, but only once the window is genuinely full —
        // a partially-filled window is zero-padded audio and would classify as junk.
        guard ring.count == AudioFormat.windowSamples,
              samplesSinceLastHop >= AudioFormat.hopSamples else { return }
        samplesSinceLastHop = 0

        let window = ring
        let active = vad.isActive(window)
        onWindow?(window, active)
    }
}
