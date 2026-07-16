import Foundation

/// One logged mood reading.
struct MoodSample: Codable, Identifiable, Equatable {
    let id: UUID
    let mood: BudgieMood
    let at: Date

    init(mood: BudgieMood, at: Date) {
        self.id = UUID()
        self.mood = mood
        self.at = at
    }
}

/// A contiguous run of the same mood — what the timeline actually draws.
struct MoodSpan: Identifiable, Equatable {
    let id = UUID()
    let mood: BudgieMood
    let start: Date
    var end: Date

    var duration: TimeInterval { end.timeIntervalSince(start) }
}

/// Rolling log of the bird's mood, persisted to Documents.
///
/// The device could never do this — it had no storage worth the name and no
/// screen to show it on. It's the main thing the phone buys us.
///
/// We store *transitions*, not one sample per second: a bird that beak-grinds
/// for two hours is one span, not 7,200 rows.
@MainActor
@Observable
final class MoodHistory {
    private(set) var samples: [MoodSample] = []

    /// How long we keep history.
    private let retention: TimeInterval = 7 * 24 * 3600

    private let fileURL: URL = {
        let dir = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        return dir.appendingPathComponent("mood_history.json")
    }()

    init() { load() }

    /// Record a reading. Consecutive identical moods collapse into one span, so
    /// call this every hop — it's cheap and idempotent.
    func record(_ mood: BudgieMood, at date: Date = Date()) {
        if let last = samples.last, last.mood == mood {
            return  // still in the same span; nothing to write
        }
        samples.append(MoodSample(mood: mood, at: date))
        prune()
        save()
    }

    // MARK: - Derived views

    /// Contiguous spans within a day, with each span ending where the next begins.
    func spans(on day: Date = Date(), now: Date = Date()) -> [MoodSpan] {
        let cal = Calendar.current
        let dayStart = cal.startOfDay(for: day)
        guard let dayEnd = cal.date(byAdding: .day, value: 1, to: dayStart) else { return [] }

        let inDay = samples.filter { $0.at >= dayStart && $0.at < dayEnd }
        guard !inDay.isEmpty else { return [] }

        var out: [MoodSpan] = []
        for (i, s) in inDay.enumerated() {
            // A span runs until the next sample, or until "now" for the live one.
            let next = i + 1 < inDay.count ? inDay[i + 1].at : min(now, dayEnd)
            guard next > s.at else { continue }
            out.append(MoodSpan(mood: s.mood, start: s.at, end: next))
        }
        return out
    }

    /// Total time spent in each mood on a given day, most time first.
    func totals(on day: Date = Date(), now: Date = Date()) -> [(mood: BudgieMood, duration: TimeInterval)] {
        var acc: [BudgieMood: TimeInterval] = [:]
        for span in spans(on: day, now: now) {
            acc[span.mood, default: 0] += span.duration
        }
        return acc.sorted { $0.value > $1.value }.map { (mood: $0.key, duration: $0.value) }
    }

    /// Share of *vocal* time (excludes quiet) — "what was your bird saying today".
    func vocalTotals(on day: Date = Date(), now: Date = Date()) -> [(mood: BudgieMood, duration: TimeInterval)] {
        totals(on: day, now: now).filter { $0.mood != .quiet }
    }

    /// The headline for a day: the most common non-quiet mood (excluding beak grinding).
    func headline(on day: Date = Date(), now: Date = Date()) -> BudgieMood? {
        vocalTotals(on: day, now: now).first { $0.mood != .beakGrind }?.mood
    }

    func clear() {
        samples.removeAll()
        save()
    }

    // MARK: - Persistence

    private func prune() {
        let cutoff = Date().addingTimeInterval(-retention)
        samples.removeAll { $0.at < cutoff }
    }

    private func load() {
        guard let data = try? Data(contentsOf: fileURL) else { return }
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        samples = (try? decoder.decode([MoodSample].self, from: data)) ?? []
        prune()
    }

    private func save() {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        guard let data = try? encoder.encode(samples) else { return }
        try? data.write(to: fileURL, options: .atomic)
    }
}
