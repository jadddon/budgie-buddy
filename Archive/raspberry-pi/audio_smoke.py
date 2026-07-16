"""Capture from the I2S mic and report basic stats.

The I2S mic via PortAudio defaults to raw `hw:0,0`, which only supports the
mic's native 48kHz. We capture at 48kHz and decimate to 16kHz with a
polyphase low-pass (numpy fallback if scipy not present).
"""
import sys
import numpy as np
import sounddevice as sd

NATIVE_RATE = 48000
TARGET_RATE = 16000
DECIMATE_FACTOR = NATIVE_RATE // TARGET_RATE  # 3


def find_voicehat_index() -> int:
    devices = sd.query_devices()
    for i, d in enumerate(devices):
        name = d["name"].lower()
        if d["max_input_channels"] > 0 and ("voicehat" in name or "googlevoi" in name):
            return i
    raise RuntimeError("voicehat input device not found")


def decimate_3x(audio_48k: np.ndarray) -> np.ndarray:
    """Decimate 48kHz -> 16kHz. Use scipy if available, else simple slice."""
    try:
        from scipy.signal import resample_poly
        return resample_poly(audio_48k, up=1, down=DECIMATE_FACTOR).astype(np.float32)
    except ImportError:
        return audio_48k[::DECIMATE_FACTOR].astype(np.float32)


def main() -> int:
    idx = find_voicehat_index()
    info = sd.query_devices(idx)
    print(f"Using device {idx}: {info['name']}")
    print(f"  default samplerate: {info['default_samplerate']}")
    print(f"  max input channels: {info['max_input_channels']}")

    secs = 3
    channels = 2
    n_samples = NATIVE_RATE * secs
    print(f"\nCapturing {secs}s @ {NATIVE_RATE}Hz, {channels} ch (make noise!)...")
    rec = sd.rec(n_samples, samplerate=NATIVE_RATE, channels=channels,
                 dtype="int16", device=idx)
    sd.wait()
    print("Done.")

    print(f"\nRaw shape: {rec.shape} dtype: {rec.dtype}")
    for ch in range(rec.shape[1]):
        col = rec[:, ch].astype(np.float32)
        rms = float(np.sqrt(np.mean(col ** 2)))
        peak = int(np.max(np.abs(col)))
        print(f"  channel {ch}: peak={peak:>6}  rms={rms:.1f}")

    mono_48k = rec[:, 0].astype(np.float32) / 32768.0
    mono_16k = decimate_3x(mono_48k)
    print(f"\nDecimated mono shape: {mono_16k.shape} "
          f"(expected ~{TARGET_RATE * secs})")
    rms_norm = float(np.sqrt(np.mean(mono_16k ** 2)))
    print(f"Normalised mono rms (16kHz): {rms_norm:.6f}  "
          f"(VAD threshold = 0.000946)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
