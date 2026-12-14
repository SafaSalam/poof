import sys
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

# Public-domain portrait from MediaPipe's own test assets. Downloaded on demand (never
# committed) to exercise the real segmentation model on a real person.
PORTRAIT_URL = "https://storage.googleapis.com/mediapipe-assets/portrait.jpg"


@pytest.fixture
def person_frame():
    """1280x720 synthetic frame and an ellipse 'person' mask (engine tests only)."""
    h, w = 720, 1280
    yy, xx = np.mgrid[0:h, 0:w]
    frame = np.dstack([(xx * 255 // w), (yy * 255 // h), np.full((h, w), 90)]).astype(np.uint8)
    mask = np.zeros((h, w), np.float32)
    cv2.ellipse(mask, (640, 560), (230, 330), 0, 0, 360, 1.0, -1)
    cv2.circle(mask, (640, 230), 110, 1.0, -1)
    mask = cv2.GaussianBlur(mask, (0, 0), 3)
    frame[mask > 0.5] = (60, 90, 160)
    return frame, mask


@pytest.fixture(scope="session")
def portrait():
    from poof.config import cache_dir
    from poof.core.camera import cover_resize

    path = cache_dir() / "testdata" / "portrait.jpg"
    if not path.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(PORTRAIT_URL, timeout=20) as r:
                path.write_bytes(r.read())
        except Exception as exc:
            pytest.skip(f"portrait test image unavailable offline: {exc}")
    img = cv2.imread(str(path))
    h = img.shape[0]
    img = img[: int(h * 0.62)]  # head-and-shoulders, like a webcam
    return cover_resize(img, 1280, 720)


@pytest.fixture(scope="session")
def segmenter():
    from poof.core.segmentation import MediaPipeSegmenter, SegmentationUnavailable

    try:
        seg = MediaPipeSegmenter("fast")
    except SegmentationUnavailable as exc:
        pytest.skip(str(exc))
    yield seg
    seg.close()
