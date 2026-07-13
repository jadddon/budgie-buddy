import SwiftUI

/// The bird's day: a timeline of moods plus a breakdown of what it spent its
/// time doing. This is the part the Pi could never have done.
struct HistoryView: View {
    @Environment(BudgieBuddyModel.self) private var model
    @State private var day = Date()

    private var spans: [MoodSpan] { model.history.spans(on: day) }
    private var vocal: [(mood: BudgieMood, duration: TimeInterval)] { model.history.vocalTotals(on: day) }

    var body: some View {
        List {
            if spans.isEmpty {
                emptyState
            } else {
                Section {
                    timeline
                    if let headline = model.history.headline(on: day) {
                        HStack(spacing: 12) {
                            headline.faceImage.frame(width: 38, height: 38)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Mostly \(headline.title.lowercased())")
                                    .font(.headline)
                                Text(headline.tagline)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .padding(.vertical, 4)
                    }
                } header: {
                    Text(dayLabel).artworkText()
                }

                if !vocal.isEmpty {
                    Section {
                        ForEach(vocal, id: \.mood) { entry in
                            NavigationLink {
                                MoodDetailView(mood: entry.mood)
                            } label: {
                                breakdownRow(entry, of: vocal.reduce(0) { $0 + $1.duration })
                            }
                        }
                    } header: {
                        Text("What they were saying").artworkText()
                    }
                }

                Section {
                    let quiet = model.history.totals(on: day).first { $0.mood == .quiet }?.duration ?? 0
                    HStack {
                        BudgieMood.quiet.faceImage.frame(width: 24, height: 24)
                        Text("Silent")
                        Spacer()
                        Text(format(quiet)).foregroundStyle(.secondary).monospacedDigit()
                    }
                    Text("Budgies are quiet for much of the day — napping, eating, preening. Silence is normal.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                } header: {
                    Text("Quiet time").artworkText()
                }
            }
        }
        .artworkBackground()
        .navigationTitle("History")
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    Button("Today") { day = Date() }
                    ForEach(1..<7) { back in
                        if let d = Calendar.current.date(byAdding: .day, value: -back, to: Date()) {
                            Button(d.formatted(.dateTime.weekday(.wide))) { day = d }
                        }
                    }
                } label: {
                    Image(systemName: "calendar")
                }
            }
        }
    }

    private var dayLabel: String {
        Calendar.current.isDateInToday(day) ? "Today" : day.formatted(.dateTime.weekday(.wide).month().day())
    }

    // MARK: - Timeline

    /// A single horizontal bar. Each mood is a coloured slice, proportional to how
    /// long it lasted, laid out left-to-right in time.
    private var timeline: some View {
        VStack(alignment: .leading, spacing: 6) {
            GeometryReader { geo in
                let total = spans.reduce(0.0) { $0 + $1.duration }
                HStack(spacing: 0) {
                    ForEach(spans) { span in
                        Rectangle()
                            .fill(span.mood.tint)
                            .frame(width: total > 0 ? geo.size.width * CGFloat(span.duration / total) : 0)
                    }
                }
                .clipShape(RoundedRectangle(cornerRadius: 5))
            }
            .frame(height: 26)

            HStack {
                Text(spans.first?.start.formatted(date: .omitted, time: .shortened) ?? "")
                Spacer()
                Text(spans.last?.end.formatted(date: .omitted, time: .shortened) ?? "")
            }
            .font(.caption2)
            .foregroundStyle(.secondary)
        }
        .padding(.vertical, 6)
    }

    private func breakdownRow(_ entry: (mood: BudgieMood, duration: TimeInterval),
                              of total: TimeInterval) -> some View {
        let share = total > 0 ? entry.duration / total : 0
        return VStack(alignment: .leading, spacing: 6) {
            HStack {
                entry.mood.faceImage.frame(width: 24, height: 24)
                Text(entry.mood.title)
                Spacer()
                Text(format(entry.duration))
                    .foregroundStyle(.secondary)
                    .monospacedDigit()
            }
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule().fill(.quaternary)
                    Capsule()
                        .fill(entry.mood.tint)
                        .frame(width: geo.size.width * CGFloat(share))
                }
            }
            .frame(height: 5)
        }
        .padding(.vertical, 2)
    }

    private var emptyState: some View {
        VStack(spacing: 10) {
            BudgieMood.chatter.faceImage.frame(width: 52, height: 52)
            Text("Nothing logged yet")
                .font(.headline)
            Text("Leave Budgie Buddy listening near the cage and moods will show up here.")
                .font(.footnote)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 40)
        .listRowBackground(Color.clear)
    }

    private func format(_ t: TimeInterval) -> String {
        let mins = Int(t) / 60
        if mins < 1 { return "<1 min" }
        if mins < 60 { return "\(mins) min" }
        let h = mins / 60, m = mins % 60
        return m == 0 ? "\(h)h" : "\(h)h \(m)m"
    }
}
