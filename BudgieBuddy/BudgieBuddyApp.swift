import SwiftUI

@main
struct BudgieBuddyApp: App {
    @State private var model = BudgieBuddyModel()
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(model)
        }
        .onChange(of: scenePhase) { _, phase in
            // Foreground-only by design. No background audio mode, which means no
            // App Store review risk around continuous microphone use — and the
            // phone is meant to sit propped by the cage with the screen on anyway.
            switch phase {
            case .active:   Task { await model.start() }
            case .inactive, .background: model.stop()
            @unknown default: break
            }
        }
    }
}

struct RootView: View {
    enum Tab: String { case live, history, guide, settings }

    /// Honours `-tab history` etc. on launch, so a screen can be opened directly
    /// (`xcrun simctl launch <dev> <bundle> -tab guide`) without tapping through.
    @State private var tab: Tab = {
        let args = ProcessInfo.processInfo.arguments
        guard let i = args.firstIndex(of: "-tab"), i + 1 < args.count,
              let t = Tab(rawValue: args[i + 1]) else { return .live }
        return t
    }()

    var body: some View {
        TabView(selection: $tab) {
            NavigationStack {
                LiveFaceView()
            }
            .tabItem { Label("Live", systemImage: "waveform") }
            .tag(Tab.live)

            NavigationStack {
                HistoryView()
            }
            .tabItem { Label("History", systemImage: "chart.bar.fill") }
            .tag(Tab.history)

            NavigationStack {
                MoodGuideView()
            }
            .tabItem { Label("Guide", systemImage: "book.fill") }
            .tag(Tab.guide)

            NavigationStack {
                SettingsView()
            }
            .tabItem { Label("Settings", systemImage: "gearshape.fill") }
            .tag(Tab.settings)
        }
    }
}
