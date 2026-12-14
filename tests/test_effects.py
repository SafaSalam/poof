import numpy as np
import pytest

from poof.core.background import BackgroundProvider
from poof.core.compositor import Compositor
from poof.fx import REGISTRY
from poof.fx.base import FrameContext, FxLayers

CASES = [(eid, d) for eid in REGISTRY for d in ("out", "in")]


def run_effect(eid, direction, frame, mask, fps=30, scale=1.0):
    eff = REGISTRY[eid](direction, duration_scale=scale, seed=0)
    comp, bg = Compositor(), BackgroundProvider()
    bg.plate.update(frame, mask)
    frames, alphas, t = [], [], 0.0
    while not eff.done:
        ctx = FrameContext(frame, mask, t)
        eff.update(1 / fps, ctx)
        fx = FxLayers.for_frame(*frame.shape[:2])
        eff.render(ctx, fx)
        a = eff.person_alpha(ctx)
        out = comp.compose(ctx, bg.layer("original", frame, mask, t), a, fx)
        frames.append(out)
        alphas.append(float(np.mean(a * mask) / max(mask.mean(), 1e-6)) if isinstance(a, np.ndarray) else float(a))
        t += 1 / fps
        assert len(frames) < 400, "effect never finished"
    return eff, frames, alphas


@pytest.mark.parametrize("eid,direction", CASES)
def test_effect_runs_to_completion_with_valid_frames(person_frame, eid, direction):
    frame, mask = person_frame
    eff, frames, alphas = run_effect(eid, direction, frame, mask)
    assert all(f.shape == frame.shape and f.dtype == np.uint8 for f in frames)
    assert all(0.0 <= a <= 1.0 for a in alphas)
    final = eff.person_alpha(FrameContext(frame, mask, 0))
    if direction == "out":
        assert alphas[0] > 0.9 and final == 0.0  # starts visible, ends gone
        assert min(alphas[len(alphas) // 2:]) < 0.5
    else:
        assert alphas[0] < 0.1 and final == 1.0
    # the effect actually draws something mid-way
    mid = frames[len(frames) // 3]
    assert np.abs(mid.astype(int) - frame.astype(int)).mean() > 2


@pytest.mark.parametrize("eid", list(REGISTRY))
def test_duration_is_frame_rate_independent(person_frame, eid):
    frame, mask = person_frame
    small = frame[::4, ::4].copy(), mask[::4, ::4].copy()
    n15 = len(run_effect(eid, "out", *small, fps=15)[1])
    n30 = len(run_effect(eid, "out", *small, fps=30)[1])
    assert abs(n30 / 30 - n15 / 15) <= 1 / 15 + 1e-6


def test_duration_scale(person_frame):
    frame, mask = person_frame
    small = frame[::4, ::4].copy(), mask[::4, ::4].copy()
    n1 = len(run_effect("poof", "out", *small, scale=1.0)[1])
    n2 = len(run_effect("poof", "out", *small, scale=2.0)[1])
    assert abs(n2 - 2 * n1) <= 2


def test_effect_without_person_uses_ghost_silhouette(person_frame):
    frame, _ = person_frame
    empty = np.zeros(frame.shape[:2], np.float32)
    eff, frames, _ = run_effect("teleport", "out", frame, empty)
    assert eff.done and len(frames) > 10


def test_invisible_output_contains_no_person(person_frame):
    frame, mask = person_frame
    bg = BackgroundProvider()
    room = np.full_like(frame, 30)
    bg.plate.update(room, np.zeros_like(mask))
    ctx = FrameContext(frame, mask, 0.0)
    out = Compositor().compose(ctx, bg.layer("original", frame, mask, 0), 0.0, FxLayers.for_frame(720, 1280))
    inside = mask > 0.9
    assert np.abs(out[inside].astype(int) - 30).mean() < 3
