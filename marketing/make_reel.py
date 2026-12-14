"""Render a 15-second vertical (1080x1920) Instagram Reel / TikTok demo of POOF!.

Story: a painfully long meeting → "Wanna make a DRAMATIC exit…?" → the cursor creeps to
Leave… and backs off → Ctrl+Shift+P → POOF! → slow-motion replay → the meeting carries on
without you → end card.

The meeting is staged (generic, unbranded call UI; participants have cameras off). The
smoke effect on the "You" tile is rendered by the real POOF! engine (state machine, effect
module, particle system, clean plate and compositor), the same code path the virtual camera uses.

    python marketing/make_reel.py                               # faceless painted webcam subject
    python marketing/make_reel.py --you-video me_chest_down.mp4 # YOUR footage + real AI segmentation
    python marketing/make_reel.py --you-video me.mp4 --plate empty_room.jpg

For the most realistic result, record ~10 s of yourself from the chin down (hoodie + mug
works great), and optionally a photo of the empty background from the same spot.
"""
from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from poof.core.compositor import Compositor  # noqa: E402
from poof.core.state_machine import EffectDirector  # noqa: E402
from poof.fx import REGISTRY  # noqa: E402
from poof.fx.base import FrameContext, FxLayers  # noqa: E402

W, H, FPS, DURATION = 1080, 1920, 30, 15.0
SR = 44100

# ----------------------------------------------------------------------------- layout
PAD, GAP = 24, 14
TOP_BAR = (0, 0, W, 110)
ROW1_Y, ROW1_H = 124, 330
YOU = (PAD, ROW1_Y + ROW1_H + GAP, W - PAD, ROW1_Y + ROW1_H + GAP + 680)  # x0, y0, x1, y1
ROW3_Y = YOU[3] + GAP
CAPTION_Y = ROW3_Y + ROW1_H + 14
CONTROLS_Y = CAPTION_Y + 84
HALF_W = (W - 2 * PAD - GAP) // 2

PARTICIPANTS = [  # name, initials, avatar colour (RGB), tile rect
    ("Priya S.", "PS", (20, 160, 150), (PAD, ROW1_Y, PAD + HALF_W, ROW1_Y + ROW1_H)),
    ("Mark (Finance)", "M", (230, 120, 40), (PAD + HALF_W + GAP, ROW1_Y, W - PAD, ROW1_Y + ROW1_H)),
    ("Dana K.", "DK", (140, 90, 220), (PAD, ROW3_Y, PAD + HALF_W, ROW3_Y + ROW1_H)),
    ("Alex R.", "AR", (60, 130, 230), (PAD + HALF_W + GAP, ROW3_Y, W - PAD, ROW3_Y + ROW1_H)),
]
SPEECH = [  # start, end, speaker index, caption
    (0.0, 2.7, 1, "…so if we circle back to last week's circle-back…"),
    (2.7, 5.3, 0, "Quick one: can everyone see my screen? Slide 1 of 94."),
    (5.3, 8.0, 1, "Love that. Let's take it offline… but nobody leave."),
    (10.9, 13.0, 2, "Perfect, sounds like everyone's aligned!"),
]
HEADLINES = [  # start, end, text, highlighted words
    (0.0, 2.7, "Wanna make a DRAMATIC exit\nfrom your company meeting?", ("DRAMATIC", "exit")),
    (2.7, 4.6, "Step 1: don't click Leave.", ("don't",)),
    (4.6, 5.4, "Step 2: Ctrl + Shift + P", ("Ctrl", "+", "Shift", "P")),
    (5.4, 7.7, "POOF.", ("POOF.",)),
    (8.05, 9.45, "and just like that…", ()),
    (9.45, 10.9, "I was never here.", ("never",)),
    (10.9, 12.9, "they didn't even notice.", ("notice.",)),
]
T_POOF = 5.35
T_REPLAY = (8.0, 10.9)
T_END = 12.9
LEAVE_BTN = (W - PAD - 190, CONTROLS_Y + 14, W - PAD, CONTROLS_Y + 94)

PINK = (255, 61, 154)
YELLOW = (255, 214, 10)


# ----------------------------------------------------------------------------- fonts
def font(size: int, weight: str = "bold") -> ImageFont.FreeTypeFont:
    names = {
        "black": ["Inter-Black.otf", "InterDisplay-Black.otf", "Inter-ExtraBold.otf", "seguibl.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
        "bold": ["Inter-Bold.otf", "Inter-SemiBold.otf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
        "medium": ["Inter-Medium.otf", "Inter-Regular.otf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"],
    }[weight]
    dirs = ["/usr/share/fonts/opentype/inter", "/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts",
            "/Library/Fonts", "/System/Library/Fonts/Supplemental", str(Path.home() / "Library/Fonts")]
    for n in names:
        for d in dirs:
            p = Path(d) / n
            if p.exists():
                return ImageFont.truetype(str(p), size)
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


F = {k: font(*k) for k in [(64, "black"), (150, "black"), (30, "bold"), (26, "medium"), (24, "bold"), (56, "bold"),
                           (40, "medium"), (34, "bold"), (72, "black"), (190, "black"), (44, "bold")]}


# ----------------------------------------------------------------------------- easing
def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def ease_out_back(x: float, s: float = 1.8) -> float:
    x = min(1.0, max(0.0, x)) - 1
    return 1 + x * x * ((s + 1) * x + s)


def lerp(a, b, t):
    return a + (b - a) * t


# ----------------------------------------------------------------------------- subjects
class PaintedSubject:
    def __init__(self, w, h):
        from reel_subject import ReelSubject

        self.s = ReelSubject(w, h)

    def plate(self):
        return self.s.room_u8

    def frame(self, t, i):
        return self.s.frame(t, i)


class VideoSubject:
    """User footage + real MediaPipe segmentation (the same engine the app uses)."""

    def __init__(self, path: str, w: int, h: int, plate_path: str | None):
        from poof.core.background import CleanPlate
        from poof.core.camera import cover_resize
        from poof.core.segmentation import MaskRefiner, MediaPipeSegmenter

        cap = cv2.VideoCapture(path)
        frames = []
        while True:
            ok, f = cap.read()
            if not ok:
                break
            frames.append(cover_resize(f, w, h))
        cap.release()
        if not frames:
            raise SystemExit(f"Could not read any frames from {path}")
        seg, ref = MediaPipeSegmenter("fast"), MaskRefiner(smoothing=0.6)
        self.frames = frames
        self.masks = [ref(seg(f), f) for f in frames]
        seg.close()
        if plate_path:
            self._plate = cover_resize(cv2.imread(plate_path), w, h)
        else:
            cp = CleanPlate(fill_interval=0)
            for f, m in zip(frames, self.masks):
                cp.update(f, m)
            self._plate = cp.plate()
        self.src_fps = 30

    def plate(self):
        return self._plate

    def frame(self, t, i):
        n = len(self.frames)
        k = i % (2 * n - 2) if n > 1 else 0  # ping-pong loop: no visible jump
        k = k if k < n else 2 * n - 2 - k
        return self.frames[k], self.masks[k]


# ----------------------------------------------------------------------------- UI drawing
def rounded_mask(w, h, r):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    return np.asarray(m, np.float32)[..., None] / 255.0


def build_static() -> Image.Image:
    img = Image.new("RGB", (W, H), (18, 18, 21))
    d = ImageDraw.Draw(img)
    # top bar
    d.rectangle(TOP_BAR, fill=(26, 26, 30))
    d.text((PAD, 30), "Q4 Alignment Sync", font=F[(34, "bold")], fill=(240, 240, 245))
    d.text((PAD + 330, 38), "(Recurring)", font=F[(26, "medium")], fill=(140, 140, 150))
    for name, ini, col, (x0, y0, x1, y1) in PARTICIPANTS:
        d.rounded_rectangle((x0, y0, x1, y1), 18, fill=(38, 39, 44))
        cxy = ((x0 + x1) // 2, (y0 + y1) // 2 - 14)
        d.ellipse((cxy[0] - 64, cxy[1] - 64, cxy[0] + 64, cxy[1] + 64), fill=col)
        tw = d.textlength(ini, font=F[(56, "bold")])
        d.text((cxy[0] - tw / 2, cxy[1] - 36), ini, font=F[(56, "bold")], fill=(255, 255, 255))
        label(d, x0 + 14, y1 - 52, name, muted=name.startswith("Alex"))
    # control bar
    d.rounded_rectangle((PAD, CONTROLS_Y, W - PAD, CONTROLS_Y + 108), 26, fill=(30, 30, 35))
    xs = [PAD + 70 + k * 132 for k in range(5)]
    for x, kind in zip(xs, ("mic", "cam", "share", "react", "chat")):
        control_icon(d, x, CONTROLS_Y + 54, kind)
    return img


def label(d: ImageDraw.ImageDraw, x, y, text, muted=False):
    f = F[(26, "medium")]
    tw = d.textlength(text, font=f)
    extra = 34 if muted else 0
    d.rounded_rectangle((x, y, x + tw + 24 + extra, y + 40), 10, fill=(0, 0, 0, 150) if False else (20, 20, 24))
    if muted:
        mic_muted(d, x + 18, y + 20)
    d.text((x + 12 + extra, y + 6), text, font=f, fill=(235, 235, 240))


def mic_muted(d, x, y, s=1.0, color=(255, 90, 90)):
    d.rounded_rectangle((x - 6 * s, y - 13 * s, x + 6 * s, y + 4 * s), 6 * s, outline=color, width=max(2, int(3 * s)))
    d.line((x - 12 * s, y - 14 * s, x + 12 * s, y + 12 * s), fill=color, width=max(2, int(3 * s)))


def control_icon(d, x, y, kind):
    d.ellipse((x - 44, y - 44, x + 44, y + 44), fill=(52, 53, 60) if kind != "mic" else (70, 30, 34))
    c = (235, 235, 240)
    if kind == "mic":
        mic_muted(d, x, y + 4, 1.4)
    elif kind == "cam":
        d.rounded_rectangle((x - 20, y - 12, x + 8, y + 12), 5, outline=c, width=4)
        d.polygon([(x + 10, y - 2), (x + 22, y - 10), (x + 22, y + 10), (x + 10, y + 2)], fill=c)
    elif kind == "share":
        d.rounded_rectangle((x - 22, y - 16, x + 22, y + 14), 5, outline=c, width=4)
        d.line((x, y + 6, x, y - 8), fill=c, width=4)
        d.polygon([(x - 9, y - 4), (x + 9, y - 4), (x, y - 13)], fill=c)
    elif kind == "react":
        d.ellipse((x - 20, y - 20, x + 20, y + 20), outline=c, width=4)
        d.arc((x - 11, y - 6, x + 11, y + 12), 20, 160, fill=c, width=4)
        d.ellipse((x - 9, y - 9, x - 3, y - 3), fill=c)
        d.ellipse((x + 3, y - 9, x + 9, y - 3), fill=c)
    elif kind == "chat":
        d.rounded_rectangle((x - 20, y - 16, x + 20, y + 10), 8, outline=c, width=4)
        d.polygon([(x - 8, y + 8), (x - 14, y + 20), (x + 2, y + 8)], fill=c)


def draw_cursor(d: ImageDraw.ImageDraw, x, y, s=1.7, pressed=False):
    pts = [(0, 0), (0, 25), (6, 19), (10.5, 29), (14, 27.5), (9.8, 18.5), (18, 18.5)]
    k = s * (0.9 if pressed else 1.0)
    poly = [(x + px * k, y + py * k) for px, py in pts]
    shadow = [(px + 3, py + 4) for px, py in poly]
    d.polygon(shadow, fill=(0, 0, 0))
    d.polygon(poly, fill=(255, 255, 255), outline=(0, 0, 0))
    d.line(poly + [poly[0]], fill=(0, 0, 0), width=2)


def headline(d: ImageDraw.ImageDraw, text: str, hl: tuple, t_in: float, big: bool = False):
    """Reels-style caption: white, heavy black stroke, highlighted words in pink/yellow, pop-in."""
    f = F[(150, "black")] if big else F[(64, "black")]
    pop = ease_out_back(t_in / 0.18) if t_in < 0.18 else 1.0
    lines = text.split("\n")
    lh = f.size * 1.18
    y = (330 if not big else 250) - (len(lines) - 1) * lh / 2
    for line in lines:
        words = line.split(" ")
        widths = [d.textlength(w + " ", font=f) for w in words]
        x = W / 2 - sum(widths) / 2 + d.textlength(" ", font=f) / 2
        for w, ww in zip(words, widths):
            col = (255, 255, 255)
            if w in hl:
                col = PINK if big or w in ("DRAMATIC", "POOF.") else YELLOW
            # pop: scale around centre by drawing slightly offset (cheap and robust)
            yy = y + (1 - pop) * 40
            d.text((x, yy), w, font=f, fill=col, stroke_width=max(6, f.size // 10), stroke_fill=(0, 0, 0))
            x += ww
        y += lh


def keycaps(d: ImageDraw.ImageDraw, t: float):
    keys = [("Ctrl", 4.75), ("Shift", 4.95), ("P", 5.15)]
    f = F[(44, "bold")]
    widths = [max(110, d.textlength(k, font=f) + 60) for k, _ in keys]
    total = sum(widths) + 2 * 60
    x = W / 2 - total / 2
    y = YOU[1] + 470
    for (k, at), kw in zip(keys, widths):
        if t < at - 0.12:
            x += kw + 60
            continue
        appear = ease_out_back((t - (at - 0.12)) / 0.15)
        pressed = at <= t < at + 0.35 or t >= 5.3
        dy = 8 if pressed else 0
        top = y - 10 * (1 - appear)
        d.rounded_rectangle((x, top + 12, x + kw, top + 112), 18, fill=(10, 10, 12))
        d.rounded_rectangle((x, top + dy, x + kw, top + 100 + dy), 18,
                            fill=(255, 61, 154) if pressed else (245, 245, 248), outline=(0, 0, 0), width=3)
        tw = d.textlength(k, font=f)
        d.text((x + kw / 2 - tw / 2, top + 24 + dy), k, font=f, fill=(255, 255, 255) if pressed else (20, 20, 24))
        x += kw
        if k != "P":
            d.text((x + 16, y + 20), "+", font=f, fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
        x += 60


# ----------------------------------------------------------------------------- audio
def synth_audio(path: Path) -> None:
    n = int(SR * DURATION)
    out = np.zeros(n, np.float32)
    rng = np.random.default_rng(5)
    t_all = np.arange(n) / SR

    def add(at, sig):
        i = int(at * SR)
        j = min(n, i + len(sig))
        out[i:j] += sig[: j - i]

    def env(length, attack, decay):
        t = np.arange(int(length * SR)) / SR
        return np.minimum(t / max(attack, 1e-4), 1) * np.exp(-t / decay)

    def lowpass(x, cutoff):
        a = math.exp(-2 * math.pi * cutoff / SR)
        y = np.empty_like(x)
        acc = 0.0
        for k in range(len(x)):  # short signals only
            acc = (1 - a) * x[k] + a * acc
            y[k] = acc
        return y

    # low ambient pad (room tone of a long meeting), ducked out on the end card
    pad = 0.035 * (np.sin(2 * np.pi * 110 * t_all) + 0.6 * np.sin(2 * np.pi * 164.8 * t_all) + 0.4 * np.sin(2 * np.pi * 220.5 * t_all))
    pad *= 0.6 + 0.4 * np.sin(2 * np.pi * 0.25 * t_all)
    out += pad * np.clip((T_END - t_all) / 0.3, 0, 1)

    # hook pop
    tt = np.arange(int(0.12 * SR)) / SR
    add(0.0, 0.35 * np.sin(2 * np.pi * (900 - 5500 * tt) * tt) * np.exp(-tt / 0.04))
    # leave-button hover tick
    add(3.8, 0.2 * rng.normal(0, 1, int(0.01 * SR)) * env(0.01, 0.001, 0.003))
    # keyboard clicks
    for at in (4.75, 4.95, 5.15):
        click = rng.normal(0, 1, int(0.03 * SR)).astype(np.float32) * env(0.03, 0.0005, 0.006)
        add(at, 0.45 * click + 0.25 * np.sin(2 * np.pi * 1800 * np.arange(len(click)) / SR) * env(0.03, 0.0005, 0.004))

    def poof(scale=1.0, cutoff=1400.0):
        L = 1.3 * scale
        noise = rng.normal(0, 1, int(L * SR)).astype(np.float32)
        body = lowpass(noise, cutoff) * env(L, 0.004, 0.35 * scale) * 2.2
        tt = np.arange(int(L * SR)) / SR
        thump = np.sin(2 * np.pi * (70 / scale) * tt * (1 + 0.6 * np.exp(-tt / 0.05))) * np.exp(-tt / (0.25 * scale))
        hiss = noise * env(L, 0.002, 0.05 * scale) * 0.25
        return 0.55 * body + 0.6 * thump + hiss

    add(T_POOF, poof())
    # reverse whoosh into the replay, slowed-down poof inside it
    L = 0.45
    sw = lowpass(rng.normal(0, 1, int(L * SR)).astype(np.float32), 2500) * np.linspace(0, 1, int(L * SR)) ** 2
    add(T_REPLAY[0] - 0.4, 0.6 * sw)
    add(T_REPLAY[0] + 0.3, 0.8 * poof(scale=2.0, cutoff=700.0))
    # end card hit + shimmer
    tt = np.arange(int(1.6 * SR)) / SR
    add(T_END, 0.7 * np.sin(2 * np.pi * 55 * tt) * np.exp(-tt / 0.5))
    shimmer = sum(np.sin(2 * np.pi * f * tt) for f in (1318.5, 1760, 2093)) * np.exp(-tt / 0.6) * 0.05
    add(T_END + 0.05, shimmer)

    out /= max(1e-6, np.abs(out).max() / 0.89)
    pcm = (out * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ----------------------------------------------------------------------------- render
class EffectTile:
    """Runs the real POOF! engine on the You tile."""

    def __init__(self, subject, w, h, effect="poof"):
        self.subject, self.w, self.h, self.effect = subject, w, h, effect
        self.comp = Compositor()
        self.plate = subject.plate()  # clean plate of the empty room
        self.live = EffectDirector(seed=7)
        self.replay = EffectDirector(seed=7)

    def render(self, director: EffectDirector, t: float, i: int, dt: float) -> np.ndarray:
        frame, mask = self.subject.frame(t, i)
        ctx = FrameContext(frame, mask, t)
        director.update(dt, ctx)
        fx = FxLayers.for_frame(self.h, self.w)
        alpha = director.frame_params(ctx, fx)
        if isinstance(alpha, float) and alpha >= 1.0 and fx.empty:
            return frame
        return self.comp.compose(ctx, self.plate, alpha, fx)


def speaking_at(t):
    for a, b, who, text in SPEECH:
        if a <= t < b:
            return who, text, t - a
    return None, None, 0


def end_card(t_in: float) -> Image.Image:
    img = Image.new("RGB", (W, H))
    arr = np.zeros((H, W, 3), np.float32)
    yy = np.linspace(0, 1, H)[:, None, None]
    arr[:] = np.array((40, 8, 64), np.float32) * (1 - yy) + np.array((10, 2, 18), np.float32) * yy
    img = Image.fromarray(arr.astype(np.uint8))
    d = ImageDraw.Draw(img)
    pop = ease_out_back(t_in / 0.35)
    f = F[(190, "black")]
    text = "POOF!"
    tw = d.textlength(text, font=f)
    # gradient wordmark
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).text((W / 2 - tw / 2, 640 + (1 - pop) * 80), text, font=f, fill=255)
    grad = np.zeros((H, W, 3), np.uint8)
    xs = np.linspace(0, 1, W)[None, :, None]
    grad[:] = (np.array((61, 231, 255)) * (1 - xs) + np.array((255, 61, 154)) * xs).astype(np.uint8)
    glow = Image.fromarray(cv2.GaussianBlur(np.asarray(mask), (0, 0), 24))
    img.paste(Image.new("RGB", (W, H), (255, 61, 154)), (0, 0), glow.point(lambda v: int(v * 0.6)))
    img.paste(Image.fromarray(grad), (0, 0), mask)
    if t_in > 0.25:
        d.text((W / 2, 900), "Leave meetings like a legend.", font=F[(56, "bold")], fill=(245, 240, 255), anchor="mm")
    if t_in > 0.6:
        d.text((W / 2, 1010), "desktop app · works with Zoom, Meet & Teams", font=F[(40, "medium")], fill=(190, 170, 220), anchor="mm")
    if t_in > 0.95:
        d.rounded_rectangle((W / 2 - 300, 1120, W / 2 + 300, 1230), 55, fill=(255, 61, 154))
        d.text((W / 2, 1175), "Would you use this?", font=F[(56, "bold")], fill=(255, 255, 255), anchor="mm")
    return img


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "poof_reel.mp4"))
    ap.add_argument("--you-video", help="your own chest-down webcam clip (segmented with the real AI model)")
    ap.add_argument("--plate", help="photo of the empty background from the same camera position")
    ap.add_argument("--preview-frames", help="comma-separated times (s) to save as PNG instead of rendering video")
    args = ap.parse_args()

    tw, th = YOU[2] - YOU[0], YOU[3] - YOU[1]
    subject = VideoSubject(args.you_video, tw, th, args.plate) if args.you_video else PaintedSubject(tw, th)
    tile = EffectTile(subject, tw, th)
    static = build_static()
    tile_round = rounded_mask(tw, th, 18)
    dt = 1 / FPS
    times = [float(x) for x in args.preview_frames.split(",")] if args.preview_frames else None

    tmp = Path(tempfile.mkdtemp(prefix="poof_reel_"))
    ffmpeg = shutil.which("ffmpeg")
    proc = None
    if not times:
        audio = tmp / "audio.wav"
        synth_audio(audio)
        if ffmpeg:
            proc = subprocess.Popen(
                [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                 "-i", "-", "-i", str(audio), "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", args.out], stdin=subprocess.PIPE)
        else:
            print("ffmpeg not found: writing silent MP4 with OpenCV")
            writer = cv2.VideoWriter(args.out, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))

    n = int(DURATION * FPS)
    triggered = False
    replay_started = False
    replay_tile = None
    for i in range(n):
        t = i * dt
        if times is not None and not any(abs(t - x) < dt / 2 for x in times) and t < max(times) + dt:
            # still advance the simulation so previews match the video
            pass
        if t >= T_END:
            img = end_card(t - T_END)
        else:
            # ---- You tile content (live engine, or slow-motion replay)
            if not triggered and t >= T_POOF:
                tile.live.request_exit("poof")
                triggered = True
            in_replay = T_REPLAY[0] <= t < T_REPLAY[1]
            live_tile = tile.render(tile.live, t, i, dt)
            tile_img = live_tile
            zoom = 0.0
            if in_replay:
                rt = t - T_REPLAY[0]
                zoom = ease(rt / 0.25) * (1 - ease((rt - (T_REPLAY[1] - T_REPLAY[0] - 0.25)) / 0.25))
                if rt >= 0.25 and not replay_started:
                    tile.replay.request_exit("poof")
                    replay_started = True
                if rt < T_REPLAY[1] - T_REPLAY[0] - 0.25:
                    replay_tile = tile.render(tile.replay, t, i, dt * 0.5 if replay_started else 0.0)
                    tile_img = replay_tile
            img = static.copy()
            # tile pixels (rounded corners)
            region = np.asarray(img.crop(YOU), np.float32)
            tile_rgb = cv2.cvtColor(tile_img, cv2.COLOR_BGR2RGB).astype(np.float32)
            region = region * (1 - tile_round) + tile_rgb * tile_round
            img.paste(Image.fromarray(region.astype(np.uint8)), YOU[:2])
            d = ImageDraw.Draw(img)
            label(d, YOU[0] + 14, YOU[3] - 52, "You", muted=True)
            # top bar: REC + timer
            secs = 1 * 3600 + 47 * 60 + 12 + int(t)
            d.ellipse((W - PAD - 250, 42, W - PAD - 228, 64), fill=(235, 50, 60) if int(t * 2) % 2 == 0 else (150, 30, 40))
            d.text((W - PAD - 216, 34), f"REC  {secs // 3600:02d}:{secs // 60 % 60:02d}:{secs % 60:02d}",
                   font=F[(30, "bold")], fill=(235, 235, 240))
            # speaking participant + live captions
            who, text, st = speaking_at(t)
            if who is not None:
                x0, y0, x1, y1 = PARTICIPANTS[who][3]
                d.rounded_rectangle((x0, y0, x1, y1), 18, outline=(46, 204, 113), width=5)
                for b in range(3):
                    hgt = 8 + 14 * abs(math.sin(t * 13 + b * 1.7))
                    bx = x1 - 50 + b * 12
                    d.rounded_rectangle((bx, y0 + 30 - hgt / 2, bx + 7, y0 + 30 + hgt / 2), 3, fill=(46, 204, 113))
                if not in_replay:
                    shown = text[: max(1, int(len(text) * min(1.0, st / 1.1)))]
                    d.rounded_rectangle((PAD, CAPTION_Y, W - PAD, CAPTION_Y + 66), 14, fill=(0, 0, 0))
                    d.text((PAD + 20, CAPTION_Y + 17), f"{PARTICIPANTS[who][0].split(' (')[0]}: ", font=F[(30, "bold")], fill=(160, 200, 255))
                    nx = PAD + 20 + d.textlength(f"{PARTICIPANTS[who][0].split(' (')[0]}: ", font=F[(30, "bold")])
                    d.text((nx, CAPTION_Y + 17), shown, font=F[(26, "medium")], fill=(240, 240, 240))
            # Leave button (hover state)
            hover = 3.75 <= t < 4.55
            lx0, ly0, lx1, ly1 = LEAVE_BTN
            d.rounded_rectangle(LEAVE_BTN, 22, fill=(235, 60, 70) if hover else (205, 40, 50))
            d.text(((lx0 + lx1) / 2, (ly0 + ly1) / 2), "Leave", font=F[(34, "bold")], fill=(255, 255, 255), anchor="mm")
            if hover:
                d.rounded_rectangle((lx0 - 60, ly0 - 70, lx1, ly0 - 18), 12, fill=(250, 250, 252))
                d.text(((lx0 - 60 + lx1) / 2, ly0 - 44), "Leave meeting?", font=F[(26, "medium")], fill=(20, 20, 24), anchor="mm")
            # cursor path
            idle = (700 + 18 * math.sin(t * 0.9), 1240 + 10 * math.sin(t * 1.3))
            target = ((lx0 + lx1) / 2 - 10, (ly0 + ly1) / 2 - 6)
            if t < 2.8:
                cpos = idle
            elif t < 3.75:
                k = ease((t - 2.8) / 0.95)
                cpos = (lerp(idle[0], target[0], k), lerp(idle[1], target[1], k))
            elif t < 4.55:
                wig = 5 * math.sin((t - 3.75) * 30) * math.exp(-(t - 3.75) * 3)
                cpos = (target[0] + wig, target[1])
            else:
                k = ease((t - 4.55) / 0.5)
                away = (W / 2 + 160, YOU[1] + 380)
                cpos = (lerp(target[0], away[0], k), lerp(target[1], away[1], k))
            if not in_replay:
                draw_cursor(d, *cpos)
            if 4.6 <= t < 6.1:
                keycaps(d, t)
            # zoom for the replay
            if zoom > 0.001:
                arr = np.asarray(img)
                s = 1 + 0.32 * zoom
                cx, cy = (YOU[0] + YOU[2]) / 2, (YOU[1] + YOU[3]) / 2
                m = np.float32([[s, 0, (1 - s) * cx + (W / 2 - cx) * zoom], [0, s, (1 - s) * cy + (H / 2 - cy) * zoom]])
                arr = cv2.warpAffine(arr, m, (W, H), borderMode=cv2.BORDER_REPLICATE)
                img = Image.fromarray(arr)
                d = ImageDraw.Draw(img)
                if zoom > 0.9:
                    d.rounded_rectangle((W / 2 - 150, 1500, W / 2 + 150, 1570), 35, fill=(0, 0, 0))
                    d.text((W / 2, 1535), "REPLAY · 0.5×", font=F[(34, "bold")], fill=(255, 255, 255), anchor="mm")
            # headline captions
            for a, b, text, hl in HEADLINES:
                if a <= t < b:
                    headline(d, text, hl, t - a, big=text == "POOF.")
        if times is not None:
            if any(abs(t - x) < dt / 2 for x in times):
                p = Path(args.out).with_suffix("") .as_posix() + f"_{t:05.2f}s.png"
                img.save(p)
                print("saved", p)
            if t > max(times):
                break
            continue
        rgb = np.asarray(img.convert("RGB"))
        if proc:
            proc.stdin.write(rgb.tobytes())
        else:
            writer.write(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    if times is None:
        if proc:
            proc.stdin.close()
            proc.wait()
        else:
            writer.release()
        print(f"wrote {args.out}")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    os.environ.setdefault("GLOG_minloglevel", "2")
    main()
