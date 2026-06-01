"""Live VAD monitor — captures audio in 1-sec chunks and reports if each
chunk passed the VAD threshold. Run while playing bird_test.wav near the
mic to see if the audio is being detected as 'active'.
"""
import time
import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly

VAD_THRESHOLD = 0.000946
NATIVE_RATE = 48000
TARGET_RATE = 16000
DECIMATE = NATIVE_RATE // TARGET_RATE


def find_voicehat() -> int:
    for i, d in enumerate(sd.query_devices()):
        n = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in n or "googlevoi" in n):
            return i
    raise RuntimeError("voicehat not found")


def vad_active(audio_16k: np.ndarray) -> tuple[bool, float, float]:
    """Returns (is_active, fraction_active_frames, mean_rms)."""
    frame_len = int(TARGET_RATE * 0.030)
    n_frames = len(audio_16k) // frame_len
    framed = audio_16k[: n_frames * frame_len].reshape(n_frames, frame_len)
    rms = np.sqrt((framed ** 2).mean(axis=1))
    frac = (rms > VAD_THRESHOLD).mean()
    return frac >= 0.30, float(frac), float(rms.mean())


def main():
    idx = find_voicehat()
    print(f"using device {idx}")
    print(f"VAD threshold = {VAD_THRESHOLD}, frame frac required = 0.30\n")
    print("Make noise / play audio. Capturing 10s in 1-sec chunks:")
    print(f"{'sec':>4} {'rms':>10} {'active%':>8} {'verdict':>10}")
    print("-" * 40)
    for sec in range(10):
        rec = sd.rec(NATIVE_RATE, samplerate=NATIVE_RATE, channels=2,
                     dtype="int16", device=idx)
        sd.wait()
        mono = rec[:, 0].astype(np.float32) / 32768.0
        m16 = resample_poly(mono, 1, DECIMATE).astype(np.float32)
        active, frac, mean_rms = vad_active(m16)
        verdict = "ACTIVE" if active else "silent"
        print(f"{sec:>4} {mean_rms:>10.6f} {frac*100:>7.1f}% {verdict:>10}")


if __name__ == "__main__":
    main()
