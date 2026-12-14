import numpy as np

from poof.core.state_machine import EffectDirector, PresenceState as S
from poof.fx.base import FrameContext, FxLayers


def ctx():
    f = np.zeros((90, 160, 3), np.uint8)
    m = np.zeros((90, 160), np.float32)
    m[30:90, 60:100] = 1
    return FrameContext(f, m, 0.0)


def run(d, seconds=4.0, dt=1 / 30):
    for _ in range(int(seconds / dt)):
        c = ctx()
        d.update(dt, c)
        d.frame_params(c, FxLayers.for_frame(90, 160))


def test_full_cycle():
    d = EffectDirector(seed=1)
    seen = []
    d.add_listener(lambda a, b: seen.append(b))
    assert d.state == S.IDLE
    assert d.request_exit("poof").ok and d.state == S.DISAPPEARING
    run(d)
    assert d.state == S.INVISIBLE
    assert d.frame_params(ctx(), FxLayers.for_frame(90, 160)) == 0.0
    assert d.request_enter("portal").ok and d.state == S.ENTERING
    run(d)
    assert d.state == S.VISIBLE
    assert seen == [S.DISAPPEARING, S.INVISIBLE, S.ENTERING, S.VISIBLE]


def test_conflicting_triggers_are_rejected():
    d = EffectDirector()
    assert not d.request_enter("poof").ok  # already visible
    assert d.request_exit("teleport").ok
    for call in (lambda: d.request_exit("poof"), lambda: d.request_enter("poof"), d.request_random):
        r = call()
        assert not r.ok and "Wait" in r.message
    assert d.active_effect.id == "teleport"
    run(d)
    assert not d.request_exit("poof").ok  # already invisible
    assert not d.request_exit("nope").ok


def test_cancel_restores_previous_state_and_reset():
    d = EffectDirector()
    d.request_exit("poof")
    run(d, 0.3)
    assert d.cancel().ok and d.state == S.IDLE and d.active_effect is None
    assert not d.cancel().ok
    d.hide_instantly()
    d.request_enter("magic_dust")
    assert d.cancel().ok and d.state == S.INVISIBLE
    assert d.reset().ok and d.state == S.IDLE


def test_random_picks_correct_direction_and_varies():
    d = EffectDirector(seed=7)
    picks = []
    for _ in range(8):
        r = d.request_random()
        assert r.ok
        picks.append(r.effect)
        expected = S.DISAPPEARING if d.state == S.DISAPPEARING else S.ENTERING
        assert d.state == expected
        run(d)
    assert len(set(picks)) >= 3
    assert all(a != b for a, b in zip(picks, picks[1:]))  # never the same twice in a row


def test_repeated_triggers_many_cycles():
    d = EffectDirector(density=0.3)
    for i in range(30):
        eid = ["poof", "teleport", "magic_dust", "portal"][i % 4]
        assert d.toggle(eid).ok
        run(d, 3.5, dt=1 / 15)
    assert d.completed == 30 and d.state == S.VISIBLE


def test_huge_dt_is_clamped():
    d = EffectDirector()
    d.request_exit("poof")
    c = ctx()
    d.update(5.0, c)  # a 5 s stall must not skip the whole effect
    assert d.state == S.DISAPPEARING
