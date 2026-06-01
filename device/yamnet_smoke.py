"""Phase 0 smoke test: verify YAMNet TFLite + classifier on Pi match the Mac.

Slices bird_test.wav into the same 3-sec / 1-sec-hop windows as predict.py,
runs each window through TFLite YAMNet + the linear classifier, and prints
per-window predictions in the same format. Compare directly against the Mac
output.

PASS criterion (per-window): the Pi's top class matches the Mac's, and
confidence is within ~0.05. Larger drift would indicate the TFLite YAMNet
embeddings diverge from the TF-Hub YAMNet embeddings the classifier was
trained on.
"""

import sys
import time
import wave
from pathlib import Path

import numpy as np
from ai_edge_litert.interpreter import Interpreter

YAMNET_PATH = Path.home() / "yamnet.tflite"
CLASSIFIER_PATH = Path.home() / "classifier.npz"
WAV_PATH = Path.home() / "bird_test.wav"

SAMPLE_RATE = 16000
WINDOW_SECONDS = 3.0
HOP_SECONDS = 1.0
WINDOW_SAMPLES = int(SAMPLE_RATE * WINDOW_SECONDS)
HOP_SAMPLES = int(SAMPLE_RATE * HOP_SECONDS)

CONFIDENCE_THRESHOLDS = {
    "angry": 0.85,
    "beak-grind": 0.65,
    "chatter": 0.60,
    "contact-call": 0.65,
}


def load_wav_mono_16k(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        n_channels = w.getnchannels()
        sampwidth = w.getsampwidth()
        n_frames = w.getnframes()
        raw = w.readframes(n_frames)
    assert sr == 16000, f"Expected 16kHz, got {sr}"
    assert sampwidth == 2, f"Expected 16-bit PCM, got {sampwidth*8}-bit"
    audio = np.frombuffer(raw, dtype=np.int16)
    if n_channels > 1:
        audio = audio.reshape(-1, n_channels).mean(axis=1).astype(np.int16)
    return audio.astype(np.float32) / 32768.0


def slice_windows(audio: np.ndarray) -> list[np.ndarray]:
    if len(audio) < WINDOW_SAMPLES:
        padded = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
        padded[: len(audio)] = audio
        return [padded]
    windows = []
    for start in range(0, len(audio) - WINDOW_SAMPLES + 1, HOP_SAMPLES):
        windows.append(audio[start : start + WINDOW_SAMPLES])
    if (len(audio) - WINDOW_SAMPLES) % HOP_SAMPLES != 0:
        windows.append(audio[-WINDOW_SAMPLES:])
    return windows


def softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max()
    e = np.exp(x)
    return e / e.sum()


def main() -> int:
    print(f"Loading YAMNet TFLite...")
    interp = Interpreter(model_path=str(YAMNET_PATH))
    interp.allocate_tensors()
    in_idx = interp.get_input_details()[0]["index"]

    embed_out = next(
        d for d in interp.get_output_details()
        if len(d["shape"]) == 2 and d["shape"][-1] == 1024
    )

    print(f"Loading classifier...")
    data = np.load(CLASSIFIER_PATH, allow_pickle=True)
    weights = data["weights"]
    bias = data["bias"]
    classes = [str(c) for c in data["classes"]]

    print(f"Loading {WAV_PATH}...")
    audio = load_wav_mono_16k(WAV_PATH)
    windows = slice_windows(audio)
    print(f"  {len(windows)} windows of {WINDOW_SECONDS}s\n")

    # Resize TFLite input to fit one 3-sec window
    interp.resize_tensor_input(in_idx, [WINDOW_SAMPLES], strict=False)
    interp.allocate_tensors()

    print(f"{'Time':>6}  {'Predicted':>14}  {'Conf':>6}  {'ms':>6}  All scores")
    print("-" * 100)

    invoke_times = []
    for i, window in enumerate(windows):
        start_t = i * HOP_SECONDS

        interp.set_tensor(in_idx, window.astype(np.float32))
        t0 = time.perf_counter()
        interp.invoke()
        dt = (time.perf_counter() - t0) * 1000
        invoke_times.append(dt)

        embeddings = interp.get_tensor(embed_out["index"])  # (frames, 1024)
        embedding = embeddings.mean(axis=0)
        probs = softmax(weights @ embedding + bias)

        top_idx = int(np.argmax(probs))
        top_class = classes[top_idx]
        top_conf = float(probs[top_idx])
        all_scores = "  ".join(
            f"{c[:4]}={probs[j]:.2f}" for j, c in enumerate(classes)
        )
        print(f"{start_t:>5.1f}s  {top_class:>14}  {top_conf:>5.2f}  {dt:>5.0f}  {all_scores}")

    print()
    print(f"YAMNet inference timing: "
          f"min={min(invoke_times):.0f}ms  "
          f"median={float(np.median(invoke_times)):.0f}ms  "
          f"max={max(invoke_times):.0f}ms  "
          f"(per 3-sec window; spec target <300ms)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
