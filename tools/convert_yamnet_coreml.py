#!/usr/bin/env python3
"""Convert YAMNet -> Core ML for the iOS app, and verify numerical parity.

The iOS app needs the SAME embedding space the Pi used, otherwise every
threshold in device/inference.py (DEFAULT_THRESHOLDS, RAW_OVERRIDE_CONF, ...)
becomes meaningless and has to be re-tuned from scratch. So we convert YAMNet
itself rather than retraining with CreateML.

Output: ios/BudgieBuddy/Resources/YAMNetEmbedding.mlpackage
  input:  waveform (48000,) float32, 16kHz mono, range [-1, 1]  (3 seconds)
  output: embedding (1024,) float32, mean-pooled over YAMNet's internal frames

That mean-pool is exactly what inference_worker.py does:
    embeddings = interp.get_tensor(embed_out_idx)   # (n_frames, 1024)
    embedding  = embeddings.mean(axis=0)            # (1024,)

The logistic-regression head (4x1024) stays OUT of the model, in Swift, so the
head can be retrained on a specific bird later without reconverting YAMNet.
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")

PROJECT = Path(__file__).resolve().parent.parent
MODELS = PROJECT / "models"
# The .mlpackage is only ever consumed by the iOS app, so it lives in the app's
# bundle rather than in models/ (which holds the Pi-side artefacts). One copy.
IOS_RESOURCES = PROJECT / "ios" / "BudgieBuddy" / "Resources"
WINDOW_SAMPLES = 48000  # 3 s @ 16 kHz


def register_missing_ops() -> None:
    """Teach coremltools the one TF op YAMNet needs that it doesn't ship.

    YAMNet's log-mel front-end computes a magnitude spectrogram as
    ComplexAbs(RFFT(frame)). coremltools converts RFFT (it has complex-tensor
    support in MIL) but has no ComplexAbs converter, so conversion dies there.

    ComplexAbs is just the elementwise modulus: |z| = sqrt(re^2 + im^2). MIL
    can pull the real and imaginary parts out of a complex tensor, so we can
    express it with ops that already exist. This is exact, not an approximation
    -- which matters, because it means the embeddings (and therefore every
    tuned threshold in device/inference.py) stay identical.

    Without this we'd have to reimplement YAMNet's STFT/mel/log front-end in
    Swift with vDSP and chase float parity by hand.
    """
    from coremltools.converters.mil import Builder as mb
    from coremltools.converters.mil.frontend.tensorflow.tf_op_registry import (
        _TF_OPS_REGISTRY,
        register_tf_op,
    )

    if "ComplexAbs" in _TF_OPS_REGISTRY:
        return

    @register_tf_op
    def ComplexAbs(context, node):  # noqa: N802 - name must match the TF op
        z = context[node.inputs[0]]
        re = mb.complex_real(data=z)
        im = mb.complex_imag(data=z)
        mag = mb.sqrt(
            x=mb.add(x=mb.mul(x=re, y=re), y=mb.mul(x=im, y=im)),
            name=node.name,
        )
        context.add(node.name, mag)

    print("      registered custom TF op: ComplexAbs -> sqrt(re^2 + im^2)")


def load_yamnet():
    """Load YAMNet from TF Hub (falls back to the Kaggle mirror)."""
    import tensorflow_hub as hub

    for url in (
        "https://tfhub.dev/google/yamnet/1",
        "https://www.kaggle.com/models/google/yamnet/TensorFlow2/yamnet/1",
    ):
        try:
            print(f"  loading {url}")
            return hub.load(url)
        except Exception as e:  # noqa: BLE001
            print(f"    failed: {type(e).__name__}: {str(e)[:120]}")
    raise SystemExit("could not load YAMNet from any source")


def main() -> int:
    import tensorflow as tf
    import coremltools as ct

    print("[1/5] Loading YAMNet from TF Hub...")
    yamnet = load_yamnet()

    # ---- Wrap: fixed-length waveform in, mean-pooled embedding out ----
    # YAMNet's signature is waveform(None,) -> (scores, embeddings, spectrogram).
    # We pin the input length and bake the mean-pool in, so Core ML hands Swift
    # a ready-to-use 1024-dim vector.
    print("[2/5] Tracing with fixed 48000-sample input...")

    class YAMNetEmbedder(tf.Module):
        def __init__(self, model):
            super().__init__()
            self.model = model

        @tf.function(input_signature=[tf.TensorSpec([WINDOW_SAMPLES], tf.float32, name="waveform")])
        def __call__(self, waveform):
            scores, embeddings, _spec = self.model(waveform)
            # Two outputs:
            #   embedding — what the budgie classifier head consumes (as on the Pi)
            #   scores    — YAMNet's own 521 AudioSet classes, mean-pooled. The Pi
            #               threw these away; the phone needs them. YAMNet's head
            #               has no "not a bird" class, so without a gate, room
            #               noise gets forced into one of the four budgie moods.
            #               Scores let us ask "is this even a bird?" first.
            return (
                tf.reduce_mean(embeddings, axis=0),  # (1024,)
                tf.reduce_mean(scores, axis=0),      # (521,)
            )

    embedder = YAMNetEmbedder(yamnet)
    concrete = embedder.__call__.get_concrete_function()

    # ---- Bird class indices, straight from YAMNet's own class map ----
    # Read them rather than hardcoding — the ordering is YAMNet's, not ours.
    import csv
    class_map = tf.io.gfile.GFile(yamnet.class_map_path().numpy().decode()).read()
    names = [row["display_name"] for row in csv.DictReader(class_map.splitlines())]

    # Curated, NOT substring-matched. Naive keyword matching pulls in
    # "Microwave oven" (mi-CROW-ave), "Singing bowl" (b-OWL) and "Vehicle horn"
    # (HONK), which would make the bird gate meaningless.
    #
    # Only the classes a budgie vocalisation could plausibly land in. Deliberately
    # excludes rooster/duck/goose (wrong bird, and a budgie won't score there) and
    # "Chirp tone" (an electronic beep, not an animal).
    BIRD_CLASSES = {
        "Bird",
        "Bird vocalization, bird call, bird song",
        "Chirp, tweet",
        "Squawk",
    }
    bird_idx = [i for i, n in enumerate(names) if n in BIRD_CLASSES]
    missing = BIRD_CLASSES - {names[i] for i in bird_idx}
    if missing:
        raise SystemExit(f"expected YAMNet classes not found: {missing}")
    print(f"      {len(names)} YAMNet classes; gating on {len(bird_idx)}:")
    for i in bird_idx:
        print(f"        [{i:3d}] {names[i]}")

    # ---- Reference output from TensorFlow (ground truth for parity) ----
    print("[3/5] Computing TF reference embedding...")
    rng = np.random.RandomState(0)
    probe = (rng.randn(WINDOW_SAMPLES).astype(np.float32) * 0.05).clip(-1, 1)
    tf_embed, tf_scores = (t.numpy() for t in embedder(tf.constant(probe)))
    print(f"      TF embedding: shape={tf_embed.shape} "
          f"mean={tf_embed.mean():.5f} std={tf_embed.std():.5f}")
    print(f"      TF scores:    shape={tf_scores.shape}")

    # ---- Convert ----
    print("[4/5] Converting to Core ML...")
    register_missing_ops()
    IOS_RESOURCES.mkdir(parents=True, exist_ok=True)
    # Let coremltools infer the output node (the traced graph's output name is
    # an internal tf name like "Identity", not something we choose), then rename
    # it to "embedding" afterwards so Swift gets a readable property.
    mlmodel = ct.convert(
        [concrete],
        source="tensorflow",
        convert_to="mlprogram",
        inputs=[ct.TensorType(name="waveform", shape=(WINDOW_SAMPLES,), dtype=np.float32)],
        minimum_deployment_target=ct.target.iOS16,
        compute_precision=ct.precision.FLOAT32,
    )

    # The traced graph names its outputs "Identity"/"Identity_1"; map them to
    # readable names by matching on shape (1024 = embedding, 521 = scores).
    spec = mlmodel.get_spec()
    for o in spec.description.output:
        dims = list(o.type.multiArrayType.shape)
        name = "embedding" if dims and dims[-1] == 1024 else "scores"
        print(f"      graph output {o.name!r} {dims} -> {name!r}")
        if o.name != name:
            ct.utils.rename_feature(spec, o.name, name)
    mlmodel = ct.models.MLModel(spec, weights_dir=mlmodel.weights_dir)

    mlmodel.short_description = (
        "YAMNet. 3s of 16kHz mono float32 -> 1024-dim mean-pooled embedding "
        "(for the Budgie Buddy logistic-regression head) + 521 mean-pooled "
        "AudioSet class scores (used to gate on 'is this actually a bird?')."
    )
    mlmodel.input_description["waveform"] = "48000 float32 samples, 16kHz mono, [-1,1]"
    mlmodel.output_description["embedding"] = "1024-dim mean-pooled YAMNet embedding"
    mlmodel.output_description["scores"] = "521 mean-pooled AudioSet class scores"

    out = IOS_RESOURCES / "YAMNetEmbedding.mlpackage"
    import shutil
    shutil.rmtree(out, ignore_errors=True)  # .save() won't overwrite a package
    mlmodel.save(str(out))
    print(f"      saved -> {out}")

    # Ship the bird indices next to the classifier so Swift doesn't hardcode them.
    ios_res = IOS_RESOURCES
    if True:
        import json
        (ios_res / "yamnet_bird_classes.json").write_text(json.dumps({
            "note": "Indices into YAMNet's 521 AudioSet scores that indicate a bird.",
            "indices": bird_idx,
            "names": [names[i] for i in bird_idx],
        }, indent=2))
        print(f"      saved -> {ios_res / 'yamnet_bird_classes.json'}")

    # ---- Parity check: Core ML vs TensorFlow ----
    print("[5/5] Verifying Core ML matches TensorFlow...")
    pred = mlmodel.predict({"waveform": probe})
    ml_embed = np.asarray(pred["embedding"]).flatten()

    if ml_embed.shape != tf_embed.shape:
        print(f"  ✗ SHAPE MISMATCH: coreml={ml_embed.shape} tf={tf_embed.shape}")
        return 1

    abs_err = np.abs(ml_embed - tf_embed)
    denom = np.linalg.norm(ml_embed) * np.linalg.norm(tf_embed)
    cos = float(ml_embed @ tf_embed / denom) if denom else 0.0
    print(f"      max abs err : {abs_err.max():.6f}")
    print(f"      mean abs err: {abs_err.mean():.6f}")
    print(f"      cosine sim  : {cos:.8f}")

    # The embedding only matters insofar as it produces the same class
    # probabilities, so check the thing we actually care about.
    clf = MODELS / "classifier.npz"
    if clf.exists():
        d = np.load(clf, allow_pickle=True)
        W, b = d["weights"], d["bias"]
        classes = [str(c) for c in d["classes"]]

        def probs(e):
            logits = W @ e + b
            p = np.exp(logits - logits.max())
            return p / p.sum()

        p_tf, p_ml = probs(tf_embed), probs(ml_embed)
        print("\n      class probabilities (the thing thresholds act on):")
        for c, a, bb in zip(classes, p_tf, p_ml):
            print(f"        {c:<13} tf={a:.6f}  coreml={bb:.6f}  Δ={abs(a-bb):.6f}")
        prob_err = float(np.abs(p_tf - p_ml).max())
        print(f"      max prob delta: {prob_err:.6f}")
    else:
        prob_err = 0.0
        print("      (classifier.npz missing — skipped prob check)")

    ok = cos > 0.9999 and prob_err < 1e-3
    print("\n" + ("  ✓ PARITY OK — tuned thresholds transfer as-is."
                  if ok else "  ✗ PARITY FAILED — do not trust the tuned thresholds."))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
