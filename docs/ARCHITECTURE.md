# POOF! architecture

## Threads and data flow

```mermaid
flowchart LR
    subgraph T1["poof-camera thread"]
        CAM["CameraManager<br/>OpenCV capture · MJPG<br/>auto-reconnect"]
    end
    subgraph T2["poof-segmentation thread"]
        SEG["MediaPipe Image Segmenter<br/>(selfie / multiclass)"] --> REF["MaskRefiner<br/>motion-adaptive temporal EMA<br/>guided filter · soft threshold"]
    end
    subgraph T3["poof-render thread (fixed FPS, delta-time)"]
        DIR["EffectDirector<br/>state machine"] --> FX["Effect modules<br/>POOF! · Teleport · Magic Dust · Portal"]
        FX --> PS["Particle systems<br/>glow + smoke renderers"]
        BG["BackgroundProvider<br/>clean plate · blur · nebula · green · image"]
        COMP["Compositor<br/>person α · smoke · bloom light · dim · shake"]
        PS --> COMP
        FX --> COMP
        BG --> COMP
    end
    subgraph T4["poof-vcam thread"]
        VC["VirtualCameraOutput<br/>pyvirtualcam · paced · repeats last frame"]
    end
    subgraph UI["Qt main thread"]
        WIN["MainWindow<br/>preview · effect cards · controls · settings"]
        HK["Hotkeys<br/>QShortcut + pynput global"]
    end

    CAM -- "LatestSlot&lt;CameraFrame&gt;" --> SEG
    CAM -. "raw frame fallback" .-> DIR
    REF -- "LatestSlot&lt;SegmentationResult&gt;<br/>(frame + mask, paired)" --> DIR
    COMP -- "LatestSlot&lt;frame&gt;" --> VC
    COMP -- "LatestSlot&lt;PreviewFrame&gt;" --> WIN
    VC --> DRV[("OBS Virtual Camera /<br/>Unity Capture / v4l2loopback")]
    DRV --> MEET["Zoom · Meet · Teams"]
    WIN -- "triggers (thread-safe)" --> DIR
    HK --> WIN
```

**Why `LatestSlot` everywhere?** Each hand-off is a single-item mailbox holding only the
newest value. Producers never block, consumers never see a backlog: if segmentation is slower
than the camera, old frames are dropped (and counted) instead of accumulating latency. The
render thread runs on its own clock, so effects animate smoothly at the output FPS even if
segmentation momentarily runs slower; the mask is always paired with the exact frame it was
computed from, so the person never "slides" against their mask.

## Presence state machine

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> DISAPPEARING: EXIT / POOF / random
    VISIBLE --> DISAPPEARING: EXIT / POOF / random
    DISAPPEARING --> INVISIBLE: effect done
    INVISIBLE --> ENTERING: ENTER / portal / random
    ENTERING --> VISIBLE: effect done
    DISAPPEARING --> IDLE: ESC (cancel → previous state)
    ENTERING --> INVISIBLE: ESC (cancel)
    VISIBLE --> IDLE: RESET
    INVISIBLE --> IDLE: RESET
    IDLE --> INVISIBLE: Hide instantly
```

Conflicting triggers (e.g. EXIT while already disappearing, ENTER while visible) are
rejected with a friendly message — effects never overlap or queue up. A frame that arrives
after a long stall advances the animation by at most 100 ms, so a hiccup can't skip an effect.

## Effect engine

Every effect is an independent module subclassing `poof.fx.base.Effect`:

| piece | where |
|---|---|
| initialisation (reads silhouette: bbox, centroid, edges) | `on_start(ctx)` |
| duration (natural × user scale) and progress `p ∈ [0,1]` | `Effect.duration`, `Effect.p` |
| particle state | own `ParticleSystem` instances (structure-of-arrays NumPy) |
| simulation (delta-time) | `on_update(dt, ctx)` |
| person visibility (scalar or per-pixel dissolve map) | `alpha(ctx)` |
| rendering (light, smoke, dim, shake) | `draw(ctx, fx)` |
| completion | `Effect.done` |

Each effect plays in both directions (`"out"` = disappear, `"in"` = appear). Particle
lifetimes are clamped to the effect's remaining time, so nothing is cut off when it ends.

### Rendering layers (per output frame)

1. **Person over background:** `blendLinear(frame, background, mask × person_alpha)`.
   Dissolves are noise / distance fields thresholded over time and computed at ¼ resolution.
2. **Cinematic dimming:** a global brightness ramp for dramatic moments.
3. **Smoke:** particles splat density + colour into a ¼-res buffer, binned by size and blurred
   once per bin (thousands of soft sprites for the cost of a few blurs), broken up by scrolling
   fBm noise, self-shadowed, alpha = thresholded optical depth.
4. **Light:** sparks, rims, beams, portal rings and dissolve fronts go into a ½-res additive
   buffer, get a two-radius bloom with soft tone-mapping, then are added on top.
5. **Shake:** a sub-pixel `warpAffine` on impacts.

### Clean plate (making the person actually vanish)

With the *original* background the camera still sees the person, so POOF! learns what's
behind them: `CleanPlate` absorbs pixels the segmenter is confident are background
(`accumulateWeighted` with a dilated safety margin), keeps a "seen" map, and fills
never-seen regions with a streak-free push-pull pyramid fill. *Capture clean plate*
re-learns quickly while you step out of frame for a perfect vanish.

## Module map

```
poof/
  app.py                 entry point / CLI
  config.py              Settings dataclass, JSON persistence, platform dirs
  core/
    buffers.py           LatestSlot, RateMeter
    camera.py            CameraManager, device discovery, LoopingFileSource (dev only)
    segmentation.py      MediaPipeSegmenter, MaskRefiner, guided filter, SegmentationWorker
    background.py        CleanPlate, CinematicBackground, BackgroundProvider
    compositor.py        Compositor
    state_machine.py     PresenceState, EffectDirector
    pipeline.py          Pipeline (threads, render loop, stats, rehearsal)
    vcam.py              VirtualCameraOutput (pyvirtualcam)
  fx/
    base.py              FrameContext, FxLayers, Effect
    particles.py         ParticleSystem, render_glow, render_smoke
    noise.py, imgops.py  fBm noise, easing, fast blur, push-pull fill
    smoke.py             EFFECT 1  POOF! smoke
    teleport.py          EFFECT 2  Teleport
    magic_dust.py        EFFECT 3  Magic Dust
    portal.py            EFFECT 4  Portal Entry
  ui/
    main_window.py       window, wiring, timers
    widgets.py           logo, status pills, effect cards, preview, toasts
    settings_panel.py    settings drawer
    hotkeys.py           in-app + global hotkeys
    theme.py             palette + Qt stylesheet
```

### On the graphics library

The brief suggested Pygame for effects. POOF! instead renders effects with vectorised
NumPy + OpenCV straight into the frame buffer that's sent to the virtual camera: no GPU
context, no extra copy between a Pygame surface and the video frame, and it runs identically
headless (tests, soak runs) and inside the Qt app.
