"""Standalone display server — owns the SPI display, listens on local UDP.

Runs as a separate process from device.py. Its address space NEVER touches
PortAudio/sounddevice/ALSA, so audio-related state cannot leak into the SPI
write path. device.py talks to it via UDP packets in the same format as
BroadcastingDisplay (e.g. "<frame_num>:<state>").

Usage:
    python display_server.py --rotation 90 --port 5006

Run on Pi alongside device.py; device.py should use:
    --display console --mirror-to 127.0.0.1:5006
"""
from __future__ import annotations

import argparse
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from display import ST7789Display


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--rotation", type=int, default=90, choices=[0, 90, 180, 270])
    p.add_argument("--port", type=int, default=5006)
    p.add_argument("--faces", type=Path, default=Path.home() / "faces")
    p.add_argument("--baudrate", type=int, default=8_000_000)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    print(f"[display_server] opening ST7789 (rotation={args.rotation}, "
          f"{args.baudrate/1e6}MHz)")
    disp = ST7789Display(args.faces, rotation=args.rotation,
                          spi_baudrate=args.baudrate)
    print("[display_server] display ready, showing alert as ready indicator")
    disp.show("alert")
    time.sleep(1.0)
    disp.show("quiet")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", args.port))
    print(f"[display_server] listening on 127.0.0.1:{args.port}")

    current_state = "quiet"
    last_frame = -1
    try:
        while True:
            data, addr = sock.recvfrom(256)
            try:
                text = data.decode("utf-8")
                frame_str, _, state = text.partition(":")
                frame_num = int(frame_str)
            except Exception:
                print(f"[display_server] bad packet from {addr}: {data!r}")
                continue
            if state == current_state:
                continue
            try:
                t0 = time.perf_counter()
                disp.show(state)
                ms = (time.perf_counter() - t0) * 1000
                current_state = state
                last_frame = frame_num
                print(f"[display_server] #{frame_num} {state} ({ms:.0f}ms)")
            except KeyError:
                print(f"[display_server] unknown state {state!r}")
            except Exception as e:
                print(f"[display_server] show({state}) failed: {e}")
    except KeyboardInterrupt:
        pass
    finally:
        disp.close()
        sock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
