"""Application settings: a single dataclass persisted as JSON in the user's config dir."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_NAME = "POOF!"
APP_SLUG = "poof"

RESOLUTIONS = {
    "640x360": (640, 360),
    "640x480": (640, 480),
    "960x540": (960, 540),
    "1280x720": (1280, 720),
    "1920x1080": (1920, 1080),
}
FPS_CHOICES = (15, 24, 30)

BACKGROUND_MODES = {
    "original": "Original (clean plate)",
    "blur": "Blurred original",
    "cinematic": "Cinematic nebula",
    "green": "Transparent (green screen)",
    "image": "Custom image",
}

SEGMENTATION_MODELS = {
    "fast": "Fast (selfie segmenter)",
    "quality": "Quality (multiclass, hair-aware)",
}


def config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "POOF"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "POOF"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_SLUG


def cache_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "POOF" / "cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "POOF"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / APP_SLUG


@dataclass
class Settings:
    # Camera
    camera_index: int = 0
    camera_resolution: str = "1280x720"
    camera_fps: int = 30
    mirror: bool = True

    # Output / virtual camera
    output_resolution: str = "1280x720"
    output_fps: int = 30
    vcam_backend: str = "auto"  # auto | obs | unitycapture | v4l2loopback
    vcam_autostart: bool = False

    # Effects
    selected_effect: str = "poof"
    duration_scale: float = 1.0  # 0.5 .. 2.0 multiplier on each effect's natural duration
    particle_density: float = 1.0  # 0.25 .. 2.0
    screen_shake: bool = True
    start_invisible: bool = False

    # Background
    background_mode: str = "original"
    background_image: str = ""

    # Segmentation
    segmentation_model: str = "fast"
    mask_smoothing: float = 0.5  # 0 = raw/responsive, 1 = very smooth
    edge_softness: float = 0.5  # 0 = hard edges, 1 = very soft

    # Shortcuts
    global_hotkeys: bool = True

    extra: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ helpers
    @property
    def camera_size(self) -> tuple[int, int]:
        return RESOLUTIONS.get(self.camera_resolution, (1280, 720))

    @property
    def output_size(self) -> tuple[int, int]:
        return RESOLUTIONS.get(self.output_resolution, (1280, 720))

    def clamp(self) -> "Settings":
        self.duration_scale = float(min(2.0, max(0.5, self.duration_scale)))
        self.particle_density = float(min(2.0, max(0.25, self.particle_density)))
        self.mask_smoothing = float(min(1.0, max(0.0, self.mask_smoothing)))
        self.edge_softness = float(min(1.0, max(0.0, self.edge_softness)))
        if self.camera_resolution not in RESOLUTIONS:
            self.camera_resolution = "1280x720"
        if self.output_resolution not in RESOLUTIONS:
            self.output_resolution = "1280x720"
        if self.output_fps not in FPS_CHOICES:
            self.output_fps = 30
        if self.background_mode not in BACKGROUND_MODES:
            self.background_mode = "original"
        if self.segmentation_model not in SEGMENTATION_MODELS:
            self.segmentation_model = "fast"
        return self

    # --------------------------------------------------------------- persistence
    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or (config_dir() / "settings.json")
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls().clamp()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known}).clamp()

    def save(self, path: Path | None = None) -> None:
        path = Path(path or (config_dir() / "settings.json"))
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass  # settings are a convenience; never crash the app over them
