"""Mac-side mirror viewer for Budgie Buddy.

Listens on UDP for state-change packets broadcast by the Pi
(see BroadcastingDisplay in device/display.py) and renders the matching
face PNG in a pygame window. Use this to compare what the Pi *thinks*
it's displaying against what its physical ST7789 screen actually shows.

Wire format (matches BroadcastingDisplay):
    "<frame_num>:<state>" UTF-8 per UDP packet

Usage:
    python tools/mirror_viewer.py
    python tools/mirror_viewer.py --port 5005 --faces device/faces

Then on the Pi:
    python device.py --mirror-to <mac-lan-ip>
    # or, if Pi + Mac are on the same subnet:
    python device.py --mirror-to 255.255.255.255
"""

from __future__ import annotations

import argparse
import socket
import sys
import time
from pathlib import Path

import pygame

STATES = ["quiet", "chatter", "beak-grind", "contact-call", "angry", "alert"]
EMOJI = {
    "quiet": "shh", "chatter": "chat", "beak-grind": "grind",
    "contact-call": "call", "angry": "ANGRY", "alert": "ALERT",
}

# Face PNGs are 320x240 native. Scale up so the window is comfortably
# readable; keep aspect ratio.
SCALE = 2
FACE_W, FACE_H = 320, 240
WINDOW_W, WINDOW_H = FACE_W * SCALE, FACE_H * SCALE + 60  # +60 for status bar


def load_faces(faces_dir: Path) -> dict[str, pygame.Surface]:
    out: dict[str, pygame.Surface] = {}
    for state in STATES:
        path = faces_dir / f"{state}.png"
        if not path.exists():
            raise FileNotFoundError(f"missing face PNG: {path}")
        surf = pygame.image.load(str(path)).convert()
        out[state] = pygame.transform.scale(surf, (FACE_W * SCALE, FACE_H * SCALE))
    return out


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Budgie Buddy mirror viewer")
    p.add_argument("--port", type=int, default=5005,
                   help="UDP port to listen on (default 5005)")
    p.add_argument("--faces", type=Path,
                   default=Path(__file__).parent.parent / "device" / "faces",
                   help="directory of face PNGs (default ../device/faces)")
    return p.parse_args()


def main() -> int:
    args = parse_args()

    pygame.init()
    pygame.display.set_caption("Budgie Buddy — Pi mirror")
    screen = pygame.display.set_mode((WINDOW_W, WINDOW_H))
    font = pygame.font.SysFont("Menlo", 18)
    big_font = pygame.font.SysFont("Helvetica", 28, bold=True)

    faces = load_faces(args.faces)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", args.port))
    sock.setblocking(False)
    print(f"listening on UDP 0.0.0.0:{args.port}", flush=True)
    print(f"loaded faces from {args.faces}", flush=True)

    current_state = "quiet"
    last_frame = -1
    last_packet_time: float | None = None
    last_sender = "—"
    packets_seen = 0
    dropped_total = 0

    clock = pygame.time.Clock()
    running = True

    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN and event.key in (pygame.K_q, pygame.K_ESCAPE):
                running = False

        # Drain any pending UDP packets (most recent wins for display)
        while True:
            try:
                data, addr = sock.recvfrom(256)
            except BlockingIOError:
                break
            try:
                text = data.decode("utf-8")
                frame_str, _, state = text.partition(":")
                frame_num = int(frame_str)
            except (UnicodeDecodeError, ValueError):
                print(f"  ignoring malformed packet from {addr}: {data!r}", flush=True)
                continue
            if state not in faces:
                print(f"  ignoring unknown state {state!r} from {addr}", flush=True)
                continue
            if last_frame >= 0 and frame_num > last_frame + 1:
                dropped = frame_num - last_frame - 1
                dropped_total += dropped
                print(f"  dropped {dropped} frame(s) between {last_frame} and {frame_num}",
                      flush=True)
            current_state = state
            last_frame = frame_num
            last_packet_time = time.time()
            last_sender = f"{addr[0]}"
            packets_seen += 1
            print(f"[{time.strftime('%H:%M:%S')}] #{frame_num:<5} "
                  f"{EMOJI.get(state, '?'):<6} {state}  (from {addr[0]})",
                  flush=True)

        # Render
        screen.fill((20, 20, 24))
        screen.blit(faces[current_state], (0, 0))

        # Status bar
        bar_y = FACE_H * SCALE
        pygame.draw.rect(screen, (0, 0, 0), (0, bar_y, WINDOW_W, 60))

        if last_packet_time is None:
            status = "waiting for first packet..."
            status_color = (180, 140, 60)
        else:
            age = time.time() - last_packet_time
            if age > 5:
                status = f"STALE — no update for {age:.1f}s"
                status_color = (220, 80, 80)
            else:
                status = f"live ({age:.1f}s ago)"
                status_color = (120, 220, 120)

        line1 = big_font.render(current_state, True, status_color)
        screen.blit(line1, (12, bar_y + 6))

        line2 = font.render(
            f"frame #{last_frame}  pkts={packets_seen}  dropped={dropped_total}  "
            f"from={last_sender}  {status}",
            True, (200, 200, 210),
        )
        screen.blit(line2, (12, bar_y + 38))

        pygame.display.flip()
        clock.tick(30)

    sock.close()
    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
