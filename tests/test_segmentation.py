"""Real MediaPipe segmentation on a real photo, including lighting variations."""
import cv2
import numpy as np
import pytest

from poof.core.segmentation import MaskRefiner, guided_filter


def iou(a, b):
    a, b = a > 0.5, b > 0.5
    return (a & b).sum() / max((a | b).sum(), 1)


def relight(img, gain=1.0, gamma=1.0, tint=(1, 1, 1), noise=0.0, seed=0):
    f = img.astype(np.float32) / 255
    f = np.clip(f * gain * np.array(tint, np.float32), 0, 1) ** gamma
    if noise:
        f = f + np.random.default_rng(seed).normal(0, noise, f.shape).astype(np.float32)
    return np.clip(f * 255, 0, 255).astype(np.uint8)


def test_detects_person(segmenter, portrait):
    raw = segmenter(portrait)
    mask = MaskRefiner()(raw, portrait)
    assert mask.shape == portrait.shape[:2] and mask.dtype == np.float32
    assert 0.2 < (mask > 0.5).mean() < 0.8  # head-and-shoulders occupy a sensible share
    h, w = mask.shape
    assert mask[int(h * 0.45), w // 2] > 0.9  # face/torso centre is person
    assert mask[int(h * 0.1), int(w * 0.05)] < 0.1  # top-left corner is background


@pytest.mark.parametrize("name,kw", [
    ("dim", dict(gain=0.45)),
    ("very dim + noise", dict(gain=0.3, noise=0.03)),
    ("bright", dict(gain=1.5)),
    ("warm tungsten", dict(tint=(0.6, 0.85, 1.2))),
    ("cool daylight", dict(tint=(1.2, 1.0, 0.75))),
    ("low contrast", dict(gamma=0.6)),
    ("high contrast", dict(gamma=1.6)),
])
def test_robust_to_lighting(segmenter, portrait, name, kw):
    ref = segmenter(portrait)
    var = segmenter(relight(portrait, **kw))
    score = iou(ref, var)
    print(f"{name}: IoU {score:.3f}")
    assert score > 0.9, f"{name}: IoU {score:.3f}"


def test_temporal_smoothing_reduces_flicker(segmenter, portrait):
    raw_masks, smooth_masks = [], []
    ref = MaskRefiner(smoothing=0.8)
    for i in range(20):
        frame = relight(portrait, noise=0.06, seed=i)  # heavy sensor noise → raw flicker
        raw = segmenter(frame)
        raw_masks.append(cv2.resize(raw, (portrait.shape[1], portrait.shape[0])))
        smooth_masks.append(ref(raw, frame))
    flick = lambda ms: np.mean([np.abs(a - b).mean() for a, b in zip(ms[5:], ms[6:])])  # noqa: E731
    assert flick(smooth_masks) < flick(raw_masks)


def test_guided_filter_follows_edges():
    guide = np.zeros((64, 64), np.float32)
    guide[:, 32:] = 1.0
    src = np.zeros((64, 64), np.float32)
    src[:, 28:] = 1.0  # mask edge misplaced by 4 px
    out = guided_filter(guide, src, 6, 1e-4)
    row = out[32]
    # the sharpest transition snaps to the image edge (31→32), not the misplaced mask edge (27→28)
    assert int(np.argmax(np.diff(row))) == 31
    assert row[30] < src[32, 30]
