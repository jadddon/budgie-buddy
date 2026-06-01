---
name: Budgie Buddy state-determination rules
description: How the device picks which emoji state to show — strict active-class override over beak-grind
type: project
originSessionId: 16085007-28f6-4569-a6a7-78d4110b7e09
---
In the live inference loop on Budgie Buddy (Pi-side classifier), state selection after 5-window EMA smoothing follows a **strict active-class override** rule:

1. Compute smoothed probabilities (mean of last 5 prediction vectors).
2. Find active classes (`angry`, `chatter`, `contact-call`) whose smoothed prob ≥ their own confidence threshold (0.85 / 0.60 / 0.65).
3. If any qualify → show the highest-prob active class (even if `beak-grind`'s prob is higher).
4. Otherwise → standard argmax. `beak-grind` only wins when no active class crosses threshold. If nothing crosses any threshold, show `quiet` 🤐.
5. Alert override (`chatter` + `angry` both seen in last 10 predictions, persist 5s) still trumps everything per the spec.

**Why:** `beak-grind` is the "passive/sleepy/background" state. If the bird is actively vocalizing (chatter / contact-call / angry), that's the information-bearing signal and should win. The strict variant (require threshold crossing) is preferred over a looser margin-beat rule because the project philosophy is "fail to neutral, never to alarm" — we'd rather miss a faint chirp than flicker on YAMNet noise.

**How to apply:** Encode in `device.py`'s state-determination function. Do not regress to plain argmax-with-threshold. The CONTEXT.md spec's pseudocode predates this rule.
