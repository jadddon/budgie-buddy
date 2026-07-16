"""Subprocess that runs YAMNet TFLite + the linear classifier.

Reads 3-second audio windows (16kHz mono float32, 192000 bytes) from stdin
and writes class probabilities (4 float32s = 16 bytes) to stdout. Stderr is
free for log output.

The whole point: keep TFLite + XNNPACK + their threads out of the parent
process's address space. The parent process (device.py) needs to talk to
the SPI display, and any TFLite-loaded process empirically corrupts those
writes on the Pi Zero 2 W.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from ai_edge_litert.interpreter import Interpreter

WINDOW_SAMPLES = 48000  # 3 sec at 16kHz
READY_MARKER = b"\xff\xff\xff\xff"


def main() -> int:
    if len(sys.argv) != 3:
        sys.stderr.write("usage: inference_worker.py <yamnet.tflite> <classifier.npz>\n")
        return 2

    yamnet_path = sys.argv[1]
    classifier_path = sys.argv[2]

    sys.stderr.write(f"[worker] loading YAMNet from {yamnet_path}\n")
    # Defaults — XNNPACK on, multi-threaded. Subprocess isolation means
    # these threads can't interfere with the parent's SPI writes.
    interp = Interpreter(model_path=yamnet_path)
    interp.allocate_tensors()

    in_idx = interp.get_input_details()[0]["index"]
    embed_out_idx = next(
        d["index"] for d in interp.get_output_details()
        if len(d["shape"]) == 2 and d["shape"][-1] == 1024
    )
    interp.resize_tensor_input(in_idx, [WINDOW_SAMPLES], strict=False)
    interp.allocate_tensors()

    sys.stderr.write(f"[worker] loading classifier from {classifier_path}\n")
    data = np.load(classifier_path, allow_pickle=True)
    weights = data["weights"]
    bias = data["bias"]

    # Signal ready to parent
    sys.stdout.buffer.write(READY_MARKER)
    sys.stdout.buffer.flush()
    sys.stderr.write("[worker] ready\n")
    sys.stderr.flush()

    n_in = WINDOW_SAMPLES * 4  # float32

    while True:
        # Read exactly one window
        buf = bytearray()
        while len(buf) < n_in:
            chunk = sys.stdin.buffer.read(n_in - len(buf))
            if not chunk:
                # parent closed pipe — exit cleanly
                return 0
            buf.extend(chunk)

        window = np.frombuffer(bytes(buf), dtype=np.float32)

        interp.set_tensor(in_idx, window)
        interp.invoke()
        embeddings = interp.get_tensor(embed_out_idx)
        embedding = embeddings.mean(axis=0)

        logits = weights @ embedding + bias
        probs = np.exp(logits - logits.max())
        probs = probs / probs.sum()

        sys.stdout.buffer.write(probs.astype(np.float32).tobytes())
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    raise SystemExit(main())
