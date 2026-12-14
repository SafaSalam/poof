import numpy as np

from poof.core.background import BackgroundProvider, CleanPlate


def test_plate_learns_background_and_fills_holes():
    h, w = 120, 160
    room = np.zeros((h, w, 3), np.uint8)
    room[:] = (40, 80, 120)
    room[:, :20] = (200, 200, 200)
    mask = np.zeros((h, w), np.float32)
    mask[30:, 60:100] = 1.0
    frame = room.copy()
    frame[mask > 0] = (0, 0, 255)  # the "person"
    plate = CleanPlate(fill_interval=0)
    for _ in range(5):
        plate.update(frame, mask)
    p = plate.plate()
    assert p.shape == room.shape
    assert 0.5 < plate.coverage < 1.0
    # person region must not contain the person's colour; it's filled from surroundings
    hole = p[60:, 70:90].astype(int)
    assert np.abs(hole - np.array((40, 80, 120))).mean() < 25
    assert (hole[..., 2] < 200).all()


def test_plate_adapts_when_person_moves():
    h, w = 60, 80
    room = np.full((h, w, 3), 100, np.uint8)
    plate = CleanPlate()
    m1 = np.zeros((h, w), np.float32)
    m1[:, :40] = 1
    plate.update(room, m1)
    cov1 = plate.coverage
    m2 = np.zeros((h, w), np.float32)
    m2[:, 40:] = 1
    plate.update(room, m2)
    assert plate.coverage > cov1


def test_modes_return_frame_sized_images():
    h, w = 90, 160
    frame = np.random.default_rng(0).integers(0, 255, (h, w, 3), dtype=np.uint8)
    mask = np.zeros((h, w), np.float32)
    bp = BackgroundProvider()
    bp.plate.update(frame, mask)
    for mode in ("original", "blur", "cinematic", "green", "image"):
        out = bp.layer(mode, frame, mask, 1.0)
        assert out.shape == frame.shape and out.dtype == np.uint8
    assert (bp.layer("green", frame, mask, 0)[0, 0] == (64, 177, 0)).all()
