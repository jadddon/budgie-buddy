# Budgie Buddy — Project Context

A Raspberry Pi-based device that listens to a budgie (small parakeet) and classifies its vocalizations in real time, displaying an emoji "mood" on a small screen. This document is the comprehensive handoff for the device-side software work — the data collection, model training, and hardware setup are already complete.

## Project goal

Build a small, plush-enclosed device that sits near a budgie's cage and shows what the bird is "feeling" via emoji on a tiny display, based on real-time audio classification. The device is a gift for a friend's new female budgie.

The device should:
- Run entirely offline on the Pi (no cloud, no API calls)
- Boot autonomously when plugged in (no SSH or terminal needed by end user)
- Update the displayed face within ~1-2 seconds of vocal changes
- Be physically discreet (mic external, electronics inside plush enclosure with ventilation)

## What's already done

- ✅ ~150 budgie audio clips collected from YouTube, manually reviewed and trimmed in Audacity
- ✅ Model trained: 88% test accuracy, 4-class logistic regression on YAMNet embeddings
- ✅ Pi Zero 2 W flashed with Raspberry Pi OS Lite (64-bit, Debian Trixie)
- ✅ I2S audio enabled in `/boot/firmware/config.txt`
- ✅ INMP441 mic soldered, wired, and verified capturing audio
- ✅ Model file (`classifier.npz`) copied to Pi at `~/classifier.npz`
- ✅ Real-world test confirmed: model correctly identifies "angry" vocalizations through phone speaker → mic with 0.95+ confidence
- ⏳ Display (Waveshare 2" ST7789VW) arriving — wiring plan locked in
- ⏳ Inference loop (this is what Claude Code is being asked to build)
- ⏳ Plush enclosure assembly

## The 5 emoji states

The device displays one of 5 emoji at any time, representing the bird's current state:

| State | Emoji | Source | Meaning |
|---|---|---|---|
| quiet | 🤐 | VAD silence detection | No vocalization detected |
| chatter | 😊 | Model class | Sharp chirps, soft chatter (happy/social) |
| beak-grind | 😌 | Model class | Mechanical scratchy clicks (sleepy/content) |
| contact-call | 🤗 | Model class | Drawn-out "tweeeet!" (calling for attention) |
| angry | 😡 | Model class | Loud squawk/scream (distress) |
| alert | 😳 | **Post-processing rule** | Chatter + angry both detected within last 8 seconds |

The 4 model classes are: `angry`, `beak-grind`, `chatter`, `contact-call`. The `quiet` state is determined by VAD (energy gate), and the `alert` state is a temporal post-processing rule, not a model class.

## File system layout

### On the Mac (development)

```
~/Desktop/budgie_buddy/
├── .venv/                      # Python 3.11.9 venv with all ML deps
├── data/
│   ├── raw/                    # Original YouTube downloads
│   └── clean/                  # Manually reviewed clips
│       ├── angry/
│       ├── beak-grind/
│       ├── chatter/
│       └── contact-call/
│       (mixed/ folder exists but is excluded from training)
├── models/
│   ├── classifier.npz          # Trained model
│   └── training_report.txt     # Per-class accuracy report
├── scrape.py                   # YouTube downloader (already used)
├── train.py                    # Training pipeline (already run)
└── predict.py                  # Inference test on .wav files (already used)
```

### On the Pi (deployment target)

```
/home/jadddon/
├── classifier.npz              # Already copied here from Mac
└── (device code goes here — Claude Code will create)
```

The Pi's username is `jadddon` (three d's, matching chess.com handle), hostname `budgie`. SSH from Mac via `ssh jadddon@budgie.local` (works most of the time; sometimes the IP `192.168.1.181` is needed if mDNS flakes).

## The trained model

### Format

`classifier.npz` is a NumPy archive containing 4 arrays:

```python
import numpy as np
data = np.load("classifier.npz", allow_pickle=True)
weights = data["weights"]            # shape: (4, 1024) — logistic regression coefficients
bias = data["bias"]                  # shape: (4,) — logistic regression intercepts
classes = list(data["classes"])      # ['angry', 'beak-grind', 'chatter', 'contact-call']
vad_threshold = float(data["vad_threshold"])  # 0.000946 — RMS energy threshold for VAD
```

### Inference

Each prediction takes a 3-second window of 16kHz mono audio:

```python
# Pseudocode
embedding = yamnet(audio_window).mean_pool()  # (1024,)
logits = weights @ embedding + bias            # (4,)
probs = softmax(logits)                        # (4,)
predicted_class_idx = argmax(probs)
confidence = probs[predicted_class_idx]
```

YAMNet is loaded from TensorFlow Hub: `https://tfhub.dev/google/yamnet/1`. It expects 16kHz mono audio and returns a (n_frames, 1024) embedding tensor that should be mean-pooled to a single (1024,) vector for our classifier.

### Per-class confidence thresholds (deployment)

The model is honest but sometimes uncertain. Use these per-class thresholds before showing the corresponding emoji:

| Class | Threshold | Rationale |
|---|---|---|
| angry | 0.85 | High stakes — false positive = friend rushes to check on bird unnecessarily |
| beak-grind | 0.65 | Already very accurate; standard threshold |
| chatter | 0.60 | Common state, low stakes |
| contact-call | 0.65 | Common state, low stakes |

If the top prediction's confidence is below its threshold, the device should show 🤐 (quiet/neutral) rather than guess.

### Model performance

- Train accuracy: 0.985, test accuracy: 0.881
- Per-class recall (test): angry 0.96, beak-grind 0.95, chatter 0.80, contact-call 0.82
- Per-class precision (test): angry 0.78, beak-grind 0.98, chatter 0.75, contact-call 0.87
- Common confusion: chatter ↔ contact-call (both involve chirps; low stakes since both are "happy bird")
- Rare confusion: beak-grind → angry (~7 false positives in test set; managed by the 0.85 angry threshold)

## Hardware

### Components

| Component | Model | Notes |
|---|---|---|
| Compute | Raspberry Pi Zero 2 W (40-pin GPIO) | 64-bit ARM, 512MB RAM, ~282MB available after OS |
| Audio | AITRIP INMP441 I2S MEMS mic (3.3V) | Soldered with 6-pin headers; mic port is bottom-port (faces opposite the chip) |
| Display | Waveshare 2" ST7789VW LCD module | 240×320 SPI, separately wired (NOT a HAT) |
| Power | CanaKit 5V 2.5A micro-USB | Plug into PWR IN port, not USB |
| Storage | SanDisk 32GB microSD | Raspberry Pi OS Lite (64-bit) |

### Final wiring plan (locked in)

**Mic (already wired):**

| Mic pin | Pi physical pin | Pi GPIO | Function |
|---|---|---|---|
| VDD | 1 | — | 3.3V power |
| GND | 6 | — | Ground |
| L/R | 9 | — | Ground (selects left channel) |
| SCK | 12 | GPIO 18 | I2S bit clock |
| WS | 35 | GPIO 19 | I2S word select |
| SD | 38 | GPIO 20 | I2S serial data |

**Display (to wire when it arrives):**

| Display pin | Pi physical pin | Pi GPIO | Function |
|---|---|---|---|
| VCC | 2 | — | 5V power (display accepts 3.3V/5V) |
| GND | 14 | — | Ground |
| DIN | 19 | GPIO 10 | SPI MOSI |
| CLK | 23 | GPIO 11 | SPI clock |
| CS | 24 | GPIO 8 | SPI chip select (CE0) |
| DC | 22 | GPIO 25 | Data/command select |
| RST | 13 | GPIO 27 | Reset |
| BL | 17 | — | 3.3V always-on backlight |

**Critical:** BL must NOT go to Pin 12 (GPIO 18) — that pin is reserved for the mic's I2S bit clock. Routing BL to 3.3V (Pin 17) sidesteps this and makes the backlight always-on (no PWM brightness control needed).

**No GPIO conflicts.** The mic uses I2S pins (GPIO 18, 19, 20). The display uses SPI pins (GPIO 8, 10, 11) plus generic GPIO (25, 27). Different protocols, different pins.

### Visual GPIO map (40-pin header, oriented with microSD at bottom)

```
                            (top of GPIO header)
  Pin 39 GND                       ●●  Pin 40 GPIO 21
  Pin 37 GPIO 26                   ●●  Pin 38 GPIO 20  [mic SD]
  Pin 35 GPIO 19  [mic WS]         ●●  Pin 36 GPIO 16
  Pin 33 GPIO 13                   ●●  Pin 34 GND
  Pin 31 GPIO 6                    ●●  Pin 32 GPIO 12
  Pin 29 GPIO 5                    ●●  Pin 30 GND
  Pin 27 ID_SD                     ●●  Pin 28 ID_SC
  Pin 25 GND                       ●●  Pin 26 GPIO 7
  Pin 23 GPIO 11  [display CLK]    ●●  Pin 24 GPIO 8   [display CS]
  Pin 21 GPIO 9                    ●●  Pin 22 GPIO 25  [display DC]
  Pin 19 GPIO 10  [display DIN]    ●●  Pin 20 GND
  Pin 17 3.3V     [display BL]     ●●  Pin 18 GPIO 24
  Pin 15 GPIO 22                   ●●  Pin 16 GPIO 23
  Pin 13 GPIO 27  [display RST]    ●●  Pin 14 GND      [display GND]
  Pin 11 GPIO 17                   ●●  Pin 12 GPIO 18  [mic SCK]
  Pin 9  GND      [mic L/R]        ●●  Pin 10 GPIO 15
  Pin 7  GPIO 4                    ●●  Pin 8  GPIO 14
  Pin 5  GPIO 3                    ●●  Pin 6  GND      [mic GND]
  Pin 3  GPIO 2                    ●●  Pin 4  5V
  Pin 1  3.3V     [mic VDD]        ●●  Pin 2  5V       [display VCC]
                            (bottom of header — closest to microSD slot)
```

### Pin reference notes

- **Pin 1 location:** The corner pin closest to the microSD card slot. On the underside of the board, Pin 1 has a square solder pad (all other pins have round pads).
- **Multiple 3.3V pins:** Pins 1 and 17 both supply 3.3V from the same internal rail. They can power independent devices (mic on Pin 1, display BL on Pin 17) without conflict.
- **Multiple GND pins:** Pins 6, 9, 14, 20, 25, 30, 34, 39 are all ground. They share the same internal rail and can be used interchangeably.
- **5V pins:** Pins 2 and 4. Used for the display's VCC (which accepts 3.3V or 5V).
- **Reserved pins:** Pins 27 and 28 (ID_SD, ID_SC) are for HAT EEPROM detection — don't use for anything else.

## Pi system configuration

### Already done

In `/boot/firmware/config.txt`, these lines are appended at the bottom under `[all]`:

```
dtparam=i2s=on
dtoverlay=googlevoicehat-soundcard
```

This makes the INMP441 appear as `card 0: sndrpigooglevoi` in `arecord -l`.

### Still needed (Claude Code: do this first when starting)

Enable SPI for the display:

```bash
sudo raspi-config nonint do_spi 0
sudo reboot
```

Or interactively: `sudo raspi-config` → Interface Options → SPI → Enable → Reboot.

After reboot, verify with `lsmod | grep spi` — should show `spi_bcm2835` loaded.

### System packages already installed

- `python3-pip`, `python3-venv`, `git`
- I2S audio drivers (via the dtoverlay above)

### Python environment

There is no venv on the Pi yet. Claude Code should create one:

```bash
python3 -m venv ~/budgie_env
source ~/budgie_env/bin/activate
pip install --upgrade pip
```

Then install dependencies. **Important constraints:**

- Pi has only ~282MB RAM available; full TensorFlow won't fit. Use **TensorFlow Lite** (`tflite-runtime`) instead.
- YAMNet has a TFLite version available at `https://tfhub.dev/google/lite-model/yamnet/tflite/1`
- Other deps: `numpy`, `sounddevice` or `pyaudio` for audio capture, `Pillow` for image rendering, `adafruit-circuitpython-st7789` (or similar) for the display

If `pip install` fails with "externally managed environment," use `--break-system-packages` flag, but a venv should avoid this.

## Audio capture spec

### Format (must match what training expected)

- Sample rate: 16000 Hz
- Channels: mono
- Bit depth: 16-bit signed PCM
- Window size: 3.0 seconds (48000 samples)
- Hop size: 1.0 second (16000 samples) — i.e., new prediction every second over the last 3 seconds

### Verified capture command (proves the mic works)

```bash
arecord -D plughw:0 -c 1 -r 16000 -f S16_LE -t wav -d 5 test.wav
```

For Python live capture, use `sounddevice` with the corresponding parameters. The audio device is `plughw:0` (ALSA notation) — `sounddevice` will need to use the appropriate device index, which can be found via:

```python
import sounddevice as sd
print(sd.query_devices())
```

### VAD (voice activity detection)

The training pipeline calibrated a global RMS threshold of **0.000946** for distinguishing silent from active windows. Use this value directly — it's stored in `classifier.npz` as `vad_threshold`.

For each 3-second window:
1. Frame the window into 30ms frames
2. Compute RMS energy of each frame
3. If less than 30% of frames exceed `vad_threshold`, treat as silent → show 🤐
4. Otherwise, run inference

### Useful debugging commands

```bash
# Verify mic is recognized by ALSA
arecord -l
# Expected output includes: card 0: sndrpigooglevoi [snd_rpi_googlevoicehat_soundcar]

# Record a 5-second test clip (proves mic and audio path work)
arecord -D plughw:0 -c 1 -r 16000 -f S16_LE -t wav -d 5 test.wav
ls -lh test.wav    # should be ~157 KB for a 5-second 16kHz mono WAV

# Verify SPI is enabled (after running raspi-config and rebooting)
lsmod | grep spi
# Expected: spi_bcm2835 loaded

# List SPI device files
ls /dev/spi*
# Expected: /dev/spidev0.0 and /dev/spidev0.1

# Check available Python audio devices
python3 -c "import sounddevice as sd; print(sd.query_devices())"
# Look for an entry mentioning 'sndrpigooglevoi' or 'voicehat'

# Watch the systemd service logs in real time (after the service is set up)
sudo journalctl -u budgie-buddy.service -f

# Check Pi temperature (relevant for plush enclosure thermal design)
vcgencmd measure_temp

# Check available memory (Pi Zero 2 W is tight)
free -h
```

## What Claude Code should build

### Phase 1: Display test (verify hardware)

Write a minimal `display_test.py` that:
1. Initializes the ST7789 display with the wiring above (DC=GPIO 25, RST=GPIO 27, CS=GPIO 8, SPI bus 0)
2. Fills the screen with a solid color
3. Draws "HELLO BUDGIE" text in a large font
4. Renders one of the emoji as a fallback test

Use `adafruit-circuitpython-rgb-display` or `luma.lcd` library. Note: the Adafruit library's defaults assume different pins; explicit pin overrides will be needed.

### Phase 2: Render emoji on display

Pillow can render emoji as images:

```python
from PIL import Image, ImageDraw, ImageFont
img = Image.new("RGB", (240, 320), (0, 0, 0))
draw = ImageDraw.Draw(img)
font = ImageFont.truetype("/path/to/emoji-font.ttf", size=200)
draw.text((40, 40), "😊", font=font, embedded_color=True)
disp.image(img)
```

The Pi may need an emoji font installed: `sudo apt install -y fonts-noto-color-emoji`. The TTF path is typically `/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf`.

If emoji fonts prove fiddly on Pi (color emoji rendering can be tricky), an alternative is to **pre-render the 6 faces as 240×320 PNG images** on the Mac and copy them to the Pi. Then the device just calls `disp.image(Image.open("angry.png"))` based on the predicted state. Cleaner and faster.

### Phase 3: Inference loop

The main `device.py` script should:

1. **Load model and YAMNet** at startup
2. **Open audio capture stream** with rolling 3-second buffer, 1-second hop
3. **Loop:**
   - Read latest 3-second window from audio buffer
   - Apply VAD: if silent, set state = `quiet`
   - If active: run YAMNet → classifier → get prediction + confidence
   - Apply per-class confidence threshold; if below, set state = `quiet`
   - Apply 5-prediction EMA smoothing (averaging probabilities over last 5 windows) to prevent rapid flickering between faces
   - Update rolling buffer of last 10 predictions for alert detection
   - Check alert pattern: if both `chatter` and `angry` appear in last 10 predictions (8 seconds), set displayed state = `alert` (😳)
   - If displayed state changed, update display

#### Inference loop pseudocode

```python
import numpy as np
import sounddevice as sd
import tflite_runtime.interpreter as tflite
from collections import deque
from PIL import Image
import time

# ---------- Constants ----------
SAMPLE_RATE = 16000
WINDOW_SECONDS = 3
HOP_SECONDS = 1
WINDOW_SAMPLES = SAMPLE_RATE * WINDOW_SECONDS  # 48000
HOP_SAMPLES = SAMPLE_RATE * HOP_SECONDS         # 16000
SMOOTHING_N = 5                                 # average over last 5 predictions
ALERT_WINDOW_N = 10                             # check last 10 predictions for alert
ALERT_PERSIST_SECONDS = 5                       # keep alert face for 5s after pattern stops

CONFIDENCE_THRESHOLDS = {
    "angry": 0.85,
    "beak-grind": 0.65,
    "chatter": 0.60,
    "contact-call": 0.65,
}

FACE_IMAGES = {
    "quiet": "faces/quiet.png",
    "chatter": "faces/chatter.png",
    "beak-grind": "faces/beak-grind.png",
    "contact-call": "faces/contact-call.png",
    "angry": "faces/angry.png",
    "alert": "faces/alert.png",
}

# ---------- Setup ----------
# Load classifier
data = np.load("classifier.npz", allow_pickle=True)
weights = data["weights"]            # (4, 1024)
bias = data["bias"]                  # (4,)
classes = list(data["classes"])      # ['angry', 'beak-grind', 'chatter', 'contact-call']
vad_threshold = float(data["vad_threshold"])

# Load YAMNet TFLite
yamnet = tflite.Interpreter(model_path="yamnet.tflite")
yamnet.allocate_tensors()

# Initialize display (per wiring table — see hardware section)
disp = init_st7789_display(dc=25, rst=27, cs=8, spi_bus=0, baudrate=24_000_000)

# Pre-load face images
faces = {state: Image.open(path) for state, path in FACE_IMAGES.items()}

# State buffers
audio_buffer = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
recent_probs = deque(maxlen=SMOOTHING_N)        # for smoothing
recent_predictions = deque(maxlen=ALERT_WINDOW_N)  # for alert detection
last_alert_time = 0
current_displayed_state = None

# ---------- Helpers ----------
def is_active(window):
    """VAD: return True if window has enough non-silent frames."""
    frame_len = int(SAMPLE_RATE * 0.030)  # 30ms
    n_frames = len(window) // frame_len
    rms = np.array([
        np.sqrt(np.mean(window[i*frame_len:(i+1)*frame_len]**2))
        for i in range(n_frames)
    ])
    return np.mean(rms > vad_threshold) >= 0.3

def yamnet_embed(window):
    """Run YAMNet and return mean-pooled 1024-dim embedding."""
    yamnet.set_tensor(yamnet.get_input_details()[0]['index'], window.astype(np.float32))
    yamnet.invoke()
    embeddings = yamnet.get_tensor(yamnet.get_output_details()[1]['index'])
    return np.mean(embeddings, axis=0)  # (1024,)

def classify(embedding):
    """Linear classifier with softmax."""
    logits = weights @ embedding + bias
    probs = np.exp(logits - np.max(logits))
    return probs / np.sum(probs)

def determine_state(smoothed_probs):
    """Apply confidence thresholds; return state name or 'quiet' if uncertain."""
    top_idx = int(np.argmax(smoothed_probs))
    top_class = classes[top_idx]
    top_conf = smoothed_probs[top_idx]
    if top_conf >= CONFIDENCE_THRESHOLDS[top_class]:
        return top_class
    return "quiet"

def check_alert():
    """Return True if both chatter and angry appeared recently."""
    seen = set(recent_predictions)
    return "chatter" in seen and "angry" in seen

# ---------- Audio callback (called by sounddevice) ----------
def audio_callback(indata, frames, time_info, status):
    """Append new audio to rolling buffer."""
    global audio_buffer
    new_samples = indata[:, 0]  # mono channel
    audio_buffer = np.concatenate([audio_buffer[len(new_samples):], new_samples])

# ---------- Main loop ----------
stream = sd.InputStream(
    samplerate=SAMPLE_RATE,
    channels=1,
    dtype='float32',
    blocksize=HOP_SAMPLES,
    callback=audio_callback,
    device=find_voicehat_device(),  # helper to locate the I2S mic
)
stream.start()

# Initial display
disp.image(faces["quiet"])
current_displayed_state = "quiet"

while True:
    # Wait for next window (1-second hop)
    time.sleep(HOP_SECONDS)

    window = audio_buffer.copy()  # snapshot

    # VAD
    if not is_active(window):
        prediction = "quiet"
    else:
        # Run inference
        embedding = yamnet_embed(window)
        probs = classify(embedding)
        recent_probs.append(probs)

        # Smooth over recent predictions
        smoothed = np.mean(recent_probs, axis=0)
        prediction = determine_state(smoothed)

    recent_predictions.append(prediction)

    # Alert detection (post-processing)
    now = time.time()
    if check_alert():
        last_alert_time = now
    if now - last_alert_time < ALERT_PERSIST_SECONDS:
        displayed = "alert"
    else:
        displayed = prediction

    # Update display only if state changed (avoids unnecessary SPI writes)
    if displayed != current_displayed_state:
        disp.image(faces[displayed])
        current_displayed_state = displayed
        print(f"[{time.strftime('%H:%M:%S')}] {displayed}")
```

This is pseudocode — actual implementation will need real library imports, error handling, and library-specific display init. Treat as the structural blueprint, not copy-paste-ready code.

### Phase 4: Boot autonomously (systemd service)

Create a systemd service so the device runs on boot without SSH:

```ini
# /etc/systemd/system/budgie-buddy.service
[Unit]
Description=Budgie Buddy mood classifier
After=network.target sound.target

[Service]
Type=simple
User=jadddon
WorkingDirectory=/home/jadddon
ExecStart=/home/jadddon/budgie_env/bin/python /home/jadddon/device.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable with: `sudo systemctl enable budgie-buddy.service && sudo systemctl start budgie-buddy.service`.

The service should log to journalctl so we can diagnose remotely if something goes wrong: `sudo journalctl -u budgie-buddy.service -f`.

## Performance budget (Pi Zero 2 W constraints)

| Step | Target time | Notes |
|---|---|---|
| Audio buffer fill (1s hop) | 1000ms | Determined by hop size |
| YAMNet inference | <300ms | TFLite version on Pi Zero 2 W |
| Linear classifier | <5ms | Just a matmul |
| Display update | <50ms | SPI is fast |
| **Total per inference** | **~1.3-1.5s end-to-end latency** | Acceptable for mood display |

If TFLite YAMNet is too slow (>500ms), consider:
- Skipping every other window (predict every 2 seconds instead of every 1)
- Quantized YAMNet (smaller, slightly less accurate)
- Lighter pretrained audio model (e.g., simple MFCC + logistic regression)

## Smoothing (prevents flickering)

The model can flip-flop between adjacent classes (chatter ↔ contact-call) on borderline windows. To prevent the display from flickering:

- Maintain rolling buffer of last 5 prediction *probability vectors* (not just argmax)
- Compute mean of these 5 vectors → smoothed probabilities
- Take argmax of smoothed probabilities for display
- This adds ~5 seconds of latency for face transitions but makes the display feel stable

## Alert pattern detection (replaces the dropped "mixed" class)

The original training included a "mixed" class for when the bird interleaves chatter with screams (an alert state). That class hurt model accuracy and was dropped. Instead, detect the pattern at inference time:

```python
# Pseudocode
recent_predictions = deque(maxlen=10)  # last 10 predictions = ~10 seconds

def check_alert():
    classes_present = set(p for p in recent_predictions if p != "quiet")
    return "chatter" in classes_present and "angry" in classes_present
```

If alert is detected, override the current displayed state with `alert` (😳). The alert should persist for ~5 seconds after the pattern stops, then revert to current state.

## Plush enclosure considerations

When designing the plush enclosure:

- **Mic must be external to plush** — mounted with a small clip on the bird cage, with the wire running back to the Pi inside the plush. Plush fabric muffles audio too much.
- **Display must be visible** — cut a small window in the plush; the display sits behind it
- **Ventilation required** — Pi SoC gets warm under sustained ML inference. Need air vents in the plush. Heatsinks (3M 8810 thermal tape) on the SoC and PMIC.
- **Rigid internal frame** — Pi shouldn't bend with plush hugging. A plastic enclosure inside the plush works.

## Known issues and gotchas

1. **mDNS flaky:** `ssh budgie.local` sometimes fails. Fallback: `ssh jadddon@192.168.1.181` (or whatever IP the router assigns).
2. **GPIO 18 (Pin 12) conflict:** Display backlight on this pin would break I2S audio. Always wire BL to Pin 17 (3.3V) instead.
3. **Pi RAM is tight:** 282MB available means TensorFlow Lite (not full TF). Watch for OOM.
4. **YAMNet model size:** ~17MB. Cache it locally on Pi (don't re-download every boot).
5. **Audio capture device path:** ALSA names the I2S mic `card 0` (device `plughw:0` from `arecord`). In `sounddevice`, find via `query_devices()` and look for `sndrpigooglevoi` or similar.

## Project values / philosophy

- **Cute > impressive.** This is a gift for someone's pet bird. Whimsical reactions (😳 alert) matter more than accuracy on edge cases.
- **Fail to neutral, never to alarm.** When in doubt, show 🤐. Never show 😡 unless very confident — false alarms are worse than misses for distress signals.
- **Boot-and-go.** End user (the friend) shouldn't ever need to SSH. Plug in → wait 60s → device works.
- **Eventually upgradable.** v2 might add: actual recordings of THIS bird (instead of YouTube training data), web UI for tuning thresholds, multi-bird support, longer rolling stats ("today the bird was 60% chattery").
