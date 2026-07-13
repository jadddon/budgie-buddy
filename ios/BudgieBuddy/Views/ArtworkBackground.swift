import SwiftUI

/// The illustrated backdrop used by every screen except Live.
///
/// Live has its own artwork (`budgie_room`, with the thought bubble). The other
/// tabs use `background_1` so the app feels like one place rather than one nice
/// screen bolted to three system-default lists.
///
/// Two things are needed to make artwork show behind a `List`:
///   1. `.scrollContentBackground(.hidden)` — kills the List's own background.
///   2. clear/frosted row backgrounds — grouped-list rows are opaque by default
///      and would otherwise cover the artwork completely, leaving it visible
///      only in the margins.
///
/// The scrim is a judgement call. A full `.ultraThinMaterial` frost makes text
/// effortless to read but blurs the illustration into an unrecognisable smudge —
/// which defeats the point of having it. Instead the artwork stays legible as a
/// picture, and the *rows* carry the contrast: they're opaque enough to read
/// against, so only section headers and footers sit on bare artwork. A light
/// scrim plus a soft blur keeps those readable without hiding the room.
struct ArtworkBackground: ViewModifier {
    func body(content: Content) -> some View {
        content
            .scrollContentBackground(.hidden)
            .listRowBackground(Rectangle().fill(.regularMaterial))
            .background {
                Group {
                    if let art = UIImage(named: "background_1") {
                        GeometryReader { geo in
                            Image(uiImage: art)
                                .resizable()
                                .scaledToFill()
                                .frame(width: geo.size.width, height: geo.size.height)
                                .clipped()
                                // Heavily blurred on purpose. These screens are
                                // text-dense, and a sharp illustration behind body
                                // copy competes with it. Blurred, it reads as warm
                                // atmosphere — you still know you're in the bird's
                                // room, but nothing behind the words asks to be
                                // looked at. Live keeps its artwork sharp, because
                                // there the picture IS the content.
                                //
                                // `opaque: true` matters: without it the blur samples
                                // transparent pixels past the edges and the frame
                                // fades out at the borders.
                                .blur(radius: 22, opaque: true)
                                .overlay(Color(.systemBackground).opacity(0.34))
                        }
                    } else {
                        Color(.systemGroupedBackground)
                    }
                }
                .ignoresSafeArea()
            }
    }
}

extension View {
    /// Illustrated backdrop for the non-Live screens.
    func artworkBackground() -> some View {
        modifier(ArtworkBackground())
    }

    /// For section headers and footers, which sit directly on the artwork with no
    /// card behind them. SwiftUI's default secondary grey is tuned for a flat
    /// system background and disappears against the illustration, so these go
    /// solid black instead.
    ///
    /// Black rather than `.primary` on purpose: the artwork is light and warm in
    /// both colour schemes, so `.primary` would flip to white in dark mode and
    /// become unreadable on a light background.
    func artworkText() -> some View {
        foregroundStyle(.black)
    }
}
