import numpy as np

from poof.fx.particles import ParticleSystem, render_glow, render_smoke


def test_emit_update_and_expire():
    ps = ParticleSystem(100)
    ps.emit(np.zeros(10), np.zeros(10), vx=10.0, life=np.linspace(0.1, 1.0, 10))
    assert len(ps) == 10
    ps.update(0.5)
    assert len(ps) == 5  # lifetimes <= 0.5 expired
    assert np.allclose(ps.x[: ps.n], 5.0)


def test_capacity_is_respected():
    ps = ParticleSystem(8)
    assert ps.emit(np.zeros(20), np.zeros(20)) == 8
    assert ps.emit(np.zeros(5), np.zeros(5)) == 0


def test_motion_is_frame_rate_independent():
    finals = []
    for fps in (15, 30, 60):
        ps = ParticleSystem(10)
        ps.emit([0.0], [0.0], vx=100.0, vy=-50.0, drag=1.5, ay=80.0, life=5.0)
        for _ in range(fps):
            ps.update(1 / fps)
        finals.append((ps.x[0], ps.y[0]))
    finals = np.array(finals)
    # semi-implicit Euler converges; 15 vs 60 fps positions within a few percent
    assert np.abs(finals - finals[-1]).max() < 0.08 * np.abs(finals[-1]).max()


def test_renderers_produce_light_and_density():
    ps = ParticleSystem(100)
    ps.emit(np.full(50, 200.0), np.full(50, 100.0), life=1.0, size=np.linspace(1, 40, 50), color=(1, 0.5, 0.2))
    ps.update(0.3)
    light = np.zeros((180, 320, 3), np.float32)
    render_glow(ps, light, 0.5)
    assert light.sum() > 0 and light[50, 100].sum() > 0
    dens = np.zeros((90, 160), np.float32)
    col = np.zeros((90, 160, 3), np.float32)
    render_smoke(ps, dens, col, 0.25)
    assert dens.max() > 0 and np.isfinite(col).all()


def test_offscreen_particles_are_ignored():
    ps = ParticleSystem(10)
    ps.emit([-500.0, 5000.0], [-500.0, 5000.0], life=1.0)
    ps.update(0.1)
    light = np.zeros((10, 10, 3), np.float32)
    render_glow(ps, light, 1.0)
    assert light.sum() == 0
