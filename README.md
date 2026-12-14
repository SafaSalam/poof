<div align="center">

# POOF!

### Real-time AI virtual camera & cinematic effects studio

Vanish from your meeting in a puff of smoke. Teleport back in. Crumble into golden dust.
Arrive through a portal.

![POOF! demo](docs/media/poof_demo.gif)

<sub>Demo rendered by the real effect engine (`tools/render_demo.py`). The presenter is a
painted stand-in with a ground-truth matte, so the repo ships no photo of a real person. In
the app, the same effects run on your live webcam with MediaPipe segmentation (record your
own with `tools/record_demo.py`).</sub>

</div>

---

POOF! is a desktop app that turns your webcam into a **virtual camera** you can select in
**Zoom, Google Meet, Microsoft Teams, OBS, Discord** and anything else that takes a webcam.
Your real camera feed is segmented in real time, so effects interact with *you*: smoke bursts
from your silhouette, your body dissolves along an energy front, a portal reveals you from
its core.

![POOF! main window](docs/media/screenshot_main.png)
<sub>Main window. The preview shows the painted stand-in presenter fed through the developer test source.</sub>

## Features

- **4 effects, each with an exit and an entrance**
  - 💨 **POOF!**: a smoke burst erupts around you and you vanish behind billowing smoke (the signature effect)
  - ⚡ **Teleport**: blue energy orbits in, you glow, dissolve top-down into streaking particles, final energy burst + beam
  - ✨ **Magic Dust**: golden motes rise from your outline as you crumble into twinkling dust
  - 🌀 **Portal Entry**: an energy ring tears open and reveals you from its core, then a flourish
- **Live AI person segmentation** (MediaPipe Image Segmenter) with motion-adaptive temporal
  smoothing and guided-filter edge refinement for hair and hands
- **Clean-plate background**: POOF! learns the room behind you so you *really* disappear
- **Background modes**: original room, blurred room, animated cinematic nebula,
  transparent (green screen), or a custom image
- **Virtual camera output** via `pyvirtualcam`. It streams continuously, including while
  you're invisible and while the webcam reconnects
- **Rehearse mode**: preview effects privately while the meeting keeps seeing the live feed
- **Hotkeys**, including system-wide ones that work while your meeting app has focus
- **Presence state machine** (IDLE / ENTERING / VISIBLE / DISAPPEARING / INVISIBLE) that
  prevents conflicting animations
- Live **FPS / latency / segmentation** telemetry in the header

## Quick start

```bash
git clone https://github.com/SafaSalam/poof.git && cd poof
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m poof
```

Then click **▶ START VIRTUAL CAMERA** and pick **OBS Virtual Camera** as the camera in your
meeting app.

**Requirements:** Python 3.10–3.12 (MediaPipe wheels), a webcam, and a virtual-camera driver:

| OS | Driver |
|---|---|
| **Windows** | Install **OBS Studio 28+** (registers "OBS Virtual Camera"; OBS needn't be running). See the full **[Windows installation guide](docs/WINDOWS_SETUP.md)** |
| macOS | OBS Studio 30+; start its virtual camera once to approve the system extension |
| Linux | `sudo modprobe v4l2loopback devices=1 exclusive_caps=1 card_label=POOF` |

If no driver is available, POOF! explains what to install and keeps running in
**preview-only mode**.

## Using it

| Control | What it does |
|---|---|
| Effect cards | **Click to play**: vanish if you're visible, reappear if you're invisible. The last card clicked is also used by ENTER / EXIT |
| **ENTER** | Appear with the selected effect (when invisible) |
| **EXIT** | Disappear with the selected effect (when visible) |
| **RANDOM** | Random effect in the right direction, never the same one twice in a row |
| **RESET** | Back to normal, visible, no effect |
| 👻 Hide instantly | Go invisible without an effect: join a call hidden, then make an entrance |
| 🎬 Rehearse | Effects play only in the preview. The virtual camera is untouched |
| Processed / Original / AI mask | Preview the output, the raw camera, or the segmentation |

| Shortcut | Action |
|---|---|
| `Ctrl+Shift+P` | POOF! disappearance |
| `Ctrl+Shift+E` | Dramatic (portal) entrance |
| `Ctrl+Shift+R` | Random effect |
| `Ctrl+Shift+X` / `Ctrl+Shift+N` | Exit / enter with selected effect |
| `Esc` | Cancel the active effect (in-app only, so POOF! never steals Escape from other apps) |

System-wide hotkeys use `pynput`: they work out of the box on **Windows**, need
*Accessibility + Input Monitoring* permission on **macOS**, and need an **X11** session on
Linux (Wayland blocks global key capture). If they can't start, POOF! says why in Settings
and the in-app shortcuts keep working.

**Settings (⚙):** webcam device, resolution and FPS, mirroring · output resolution, FPS and
driver · effect duration (0.5–2×) and particle density · camera shake · start invisible ·
background mode, custom image, *Capture clean plate* · segmentation model (Fast / Quality),
temporal smoothing, edge softness · system-wide hotkeys. Settings persist between runs.

## Architecture

```mermaid
flowchart LR
    CAM["📷 Camera thread<br/>capture + reconnect"] -->|latest frame| SEG["🧠 Segmentation thread<br/>MediaPipe + mask refine"]
    SEG -->|frame + mask| R["🎬 Render thread<br/>state machine → effects →<br/>particles → compositor"]
    CAM -. raw fallback .-> R
    R -->|latest frame| VC["📡 Virtual-cam thread<br/>pyvirtualcam"]
    R -->|preview| UI["🖥️ Qt UI thread"]
    UI -->|triggers / hotkeys| R
    VC --> M["Zoom · Meet · Teams"]
```

Capture, segmentation, rendering, output and UI each run on their own thread and hand off
through "latest value" slots, so a slow stage drops frames rather than adding latency, and
the UI never blocks. See **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** for the full
diagram, the state machine, the effect-engine contract and the rendering layers.

```
poof/core   camera · segmentation · background (clean plate) · compositor · state machine · pipeline · vcam
poof/fx     particle system · effect base · smoke · teleport · magic_dust · portal
poof/ui     main window · widgets · settings panel · hotkeys · theme
tools/      benchmark · soak_test · render_demo · record_demo
tests/      57 tests: engine, effects, state machine, camera reconnects, real segmentation, vcam, end-to-end, UI
```

## Performance

Measured on a 4-vCPU cloud Linux VM with no GPU (`python tools/benchmark.py`). A typical
desktop CPU is faster. Full tables: **[docs/PERFORMANCE.md](docs/PERFORMANCE.md)**.

| Stage (1280×720) | mean | p95 |
|---|---|---|
| Segmentation: fast model inference | 6.3 ms | 8.1 ms |
| Mask refinement (temporal + guided filter) | 6.4 ms | 8.3 ms |
| Visible, no effect (passthrough) | 0.4 ms | 0.5 ms |
| Invisible (clean-plate background) | 5.5 ms | 7.8 ms |
| Effects + compositing (range across all 8 variants) | 21–28 ms | 28–39 ms |

The 10-minute soak test (149 effects back to back) held a constant 30 fps virtual-camera
output with 59 ms median / 89 ms p95 capture-to-output latency and flat memory (results in [docs/TESTING.md](docs/TESTING.md)). Recommended:
**1280×720 @ 30 fps** with the Fast model; the Quality model (~85 ms/frame on this VM) is
best on a fast CPU. The FPS pill's tooltip shows per-stage timings live.

## Testing

```bash
pip install pytest
python -m pytest -q                       # 57 tests, ~1 min
python tools/soak_test.py --minutes 10    # sustained run with effects firing every 4 s
python tools/benchmark.py                 # per-stage timings
```

What's covered, and how: [docs/TESTING.md](docs/TESTING.md).

## Design notes

- **Delta-time animation everywhere**, so effects last the same wall-clock time at 15, 24 or 30 fps
  (tested). Long stalls are clamped so an effect can't be skipped.
- **Effects are plain Python modules** subclassing `Effect`. Add one to `poof/fx/` and
  register it in `poof/fx/__init__.py`. The UI card, hotkeys, RANDOM and tests pick it up.
- Effects render with **vectorised NumPy/OpenCV** straight into the video frame rather than
  Pygame: no GPU context and no surface↔frame copies, and they run identically headless and in the app.
- The segmentation model (MediaPipe Selfie Segmenter, Apache-2.0) is **bundled**, so it works
  offline. The optional Quality model downloads on first use. No paid APIs.

## License

MIT, see [LICENSE](LICENSE). The bundled MediaPipe selfie segmentation model is Apache-2.0, see [NOTICE](NOTICE).
