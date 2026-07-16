import SwiftUI

struct CalendarPicker: View {
    @Binding var selectedDate: Date
    @Binding var showingCalendar: Bool
    let model: BudgieBuddyModel
    
    @State private var displayMonth = Date()
    
    private let calendar = Calendar.current
    private let dateFormatter: DateFormatter = {
        let df = DateFormatter()
        df.dateFormat = "MMMM yyyy"
        return df
    }()
    
    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                // Month navigation
                HStack {
                    Button {
                        withAnimation {
                            displayMonth = calendar.date(byAdding: .month, value: -1, to: displayMonth) ?? displayMonth
                        }
                    } label: {
                        Image(systemName: "chevron.left")
                            .font(.title3)
                            .foregroundStyle(.tint)
                    }
                    
                    Spacer()
                    
                    Text(dateFormatter.string(from: displayMonth))
                        .font(.title2.weight(.semibold))
                    
                    Spacer()
                    
                    Button {
                        withAnimation {
                            displayMonth = calendar.date(byAdding: .month, value: 1, to: displayMonth) ?? displayMonth
                        }
                    } label: {
                        Image(systemName: "chevron.right")
                            .font(.title3)
                            .foregroundStyle(.tint)
                    }
                }
                .padding()
                
                // Weekday headers
                HStack {
                    ForEach(calendar.shortWeekdaySymbols, id: \.self) { day in
                        Text(day)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity)
                    }
                }
                .padding(.horizontal)
                
                // Calendar grid
                LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: 7), spacing: 8) {
                    ForEach(getDaysInMonth(), id: \.self) { date in
                        if let date = date {
                            DayCell(
                                date: date,
                                isSelected: calendar.isDate(date, inSameDayAs: selectedDate),
                                hasData: !model.history.spans(on: date).isEmpty,
                                isToday: calendar.isDateInToday(date),
                                dominantMood: model.history.headline(on: date)
                            ) {
                                selectedDate = date
                                showingCalendar = false
                            }
                        } else {
                            Color.clear
                                .frame(height: 44)
                        }
                    }
                }
                .padding()
                
                Spacer()
                
                // Today button
                Button {
                    selectedDate = Date()
                    showingCalendar = false
                } label: {
                    Text("Today")
                        .font(.headline)
                        .frame(maxWidth: .infinity)
                        .padding()
                        .background(.tint)
                        .foregroundStyle(.white)
                        .clipShape(RoundedRectangle(cornerRadius: 12))
                }
                .padding()
            }
            .artworkBackground()
            .navigationTitle("Select Date")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Cancel") {
                        showingCalendar = false
                    }
                }
            }
        }
    }
    
    private func getDaysInMonth() -> [Date?] {
        guard let monthRange = calendar.range(of: .day, in: .month, for: displayMonth),
              let firstOfMonth = calendar.date(from: calendar.dateComponents([.year, .month], from: displayMonth)) else {
            return []
        }
        
        let firstWeekday = calendar.component(.weekday, from: firstOfMonth) - 1
        var days: [Date?] = Array(repeating: nil, count: firstWeekday)
        
        for day in monthRange {
            if let date = calendar.date(byAdding: .day, value: day - 1, to: firstOfMonth) {
                days.append(date)
            }
        }
        
        // Pad to complete weeks
        while days.count % 7 != 0 {
            days.append(nil)
        }
        
        return days
    }
}

struct DayCell: View {
    let date: Date
    let isSelected: Bool
    let hasData: Bool
    let isToday: Bool
    let dominantMood: BudgieMood?
    let action: () -> Void
    
    private let dayFormatter: DateFormatter = {
        let df = DateFormatter()
        df.dateFormat = "d"
        return df
    }()
    
    var body: some View {
        Button(action: action) {
            ZStack {
                RoundedRectangle(cornerRadius: 8)
                    .fill(isSelected ? Color.accentColor : (hasData ? Color.secondary.opacity(0.1) : Color.clear))
                    .overlay(
                        RoundedRectangle(cornerRadius: 8)
                            .strokeBorder(isToday ? Color.accentColor : Color.clear, lineWidth: 2)
                    )
                
                VStack(spacing: 2) {
                    Text(dayFormatter.string(from: date))
                        .font(.system(.body, design: .rounded).weight(isToday ? .bold : .medium))
                        .foregroundStyle(isSelected ? .white : .primary)
                    
                    if let mood = dominantMood {
                        Circle()
                            .fill(mood.tint)
                            .frame(width: 6, height: 6)
                    }
                }
            }
            .frame(height: 44)
        }
        .buttonStyle(.plain)
    }
}