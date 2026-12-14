# Performance measurements

All numbers were produced by `python tools/benchmark.py` (real MediaPipe models on a real
photo, the full effect engine and compositor) on a **4-vCPU cloud Linux VM with no GPU**.
That is a conservative baseline: a typical 6–8-core laptop or desktop CPU is noticeably
faster. Run the tool on your own machine to get your numbers.

How the budget works: capture, segmentation and rendering run on **separate threads**, so
at 30 fps each stage gets its own ~33 ms budget rather than sharing one.

* **Segmentation thread:** inference + refinement ≈ 13 ms at 720p (fast model), well within budget.
* **Render thread:** idle frames are nearly free; while an effect plays, 720p costs 21–28 ms
  on average, within the 33 ms budget. 1080p effects exceed it on this VM, so **720p is the
  recommended output** (and what most meeting apps transmit anyway).
* **Virtual-camera thread:** paces output and repeats the last frame if rendering is late, so
  the meeting app always gets a steady stream (see the soak test in [TESTING.md](TESTING.md)).

## Raw benchmark output

Linux-6.18.44-fc-v1607-x86_64-with-glibc2.39 · Python 3.13.18 · 4 logical CPUs · OpenCV 5.1.0

### Segmentation (per frame, real MediaPipe)

| stage | resolution | mean ms | p95 ms | max fps |
|---|---|---|---|---|
| fast model inference | 640×360 |    6.5 |    8.8 |    154 |
| mask refine (temporal + guided filter) | 640×360 |    4.6 |    5.7 |    215 |
| fast model inference | 1280×720 |    6.3 |    8.1 |    158 |
| mask refine (temporal + guided filter) | 1280×720 |    6.4 |    8.3 |    156 |
| quality model inference | 640×360 |   84.8 |   93.2 |     12 |
| mask refine (temporal + guided filter) | 640×360 |    4.9 |    6.1 |    202 |
| quality model inference | 1280×720 |   85.2 |   95.9 |     12 |
| mask refine (temporal + guided filter) | 1280×720 |    6.4 |    8.1 |    156 |

### Effects + compositing (per output frame)

| effect | resolution | mean ms | p95 ms | max fps |
|---|---|---|---|---|
| idle / visible (passthrough) | 640×360 |    0.1 |    0.1 |  15298 |
| invisible (background only) | 640×360 |    1.3 |    1.6 |    743 |
| POOF! (out) | 640×360 |    7.4 |   11.7 |    136 |
| POOF! (in) | 640×360 |    6.8 |   10.1 |    148 |
| TELEPORT (out) | 640×360 |    7.4 |    8.7 |    136 |
| TELEPORT (in) | 640×360 |    8.0 |   10.0 |    125 |
| MAGIC DUST (out) | 640×360 |    7.2 |    8.4 |    140 |
| MAGIC DUST (in) | 640×360 |    7.0 |    7.9 |    144 |
| PORTAL ENTRY (out) | 640×360 |    8.0 |   11.0 |    125 |
| PORTAL ENTRY (in) | 640×360 |    8.2 |   11.6 |    122 |
| idle / visible (passthrough) | 1280×720 |    0.4 |    0.5 |   2617 |
| invisible (background only) | 1280×720 |    5.5 |    7.8 |    180 |
| POOF! (out) | 1280×720 |   21.4 |   39.3 |     47 |
| POOF! (in) | 1280×720 |   21.4 |   34.0 |     47 |
| TELEPORT (out) | 1280×720 |   26.8 |   35.2 |     37 |
| TELEPORT (in) | 1280×720 |   28.0 |   32.4 |     36 |
| MAGIC DUST (out) | 1280×720 |   24.5 |   29.6 |     41 |
| MAGIC DUST (in) | 1280×720 |   24.2 |   28.0 |     41 |
| PORTAL ENTRY (out) | 1280×720 |   26.8 |   34.3 |     37 |
| PORTAL ENTRY (in) | 1280×720 |   25.5 |   31.5 |     39 |
| idle / visible (passthrough) | 1920×1080 |    0.7 |    1.1 |   1428 |
| invisible (background only) | 1920×1080 |   11.2 |   13.7 |     89 |
| POOF! (out) | 1920×1080 |   44.5 |   72.4 |     22 |
| POOF! (in) | 1920×1080 |   42.1 |   72.7 |     24 |
| TELEPORT (out) | 1920×1080 |   57.3 |   76.2 |     17 |
| TELEPORT (in) | 1920×1080 |   66.9 |   80.8 |     15 |
| MAGIC DUST (out) | 1920×1080 |   56.2 |   62.4 |     18 |
| MAGIC DUST (in) | 1920×1080 |   54.9 |   64.7 |     18 |
| PORTAL ENTRY (out) | 1920×1080 |   54.2 |   62.6 |     18 |
| PORTAL ENTRY (in) | 1920×1080 |   53.6 |   63.5 |     19 |

## Observations

* The **Quality** (multiclass) model takes ~85 ms per frame on this VM, so segmentation runs
  at ~12 fps. Rendering stays at 30 fps because the render thread re-uses the latest mask,
  but fast motion will show mask lag. Use it on fast CPUs, or when hair detail matters more
  than motion.
* Mask refinement cost is dominated by the guided filter at 480 px working width. Its cost is
  independent of camera resolution beyond the final resize.
* The most expensive part of every effect is full-resolution blending (`blendLinear`, smoke
  and light upsampling). Particle simulation and splatting stay under ~2 ms even with
  thousands of particles, because particles are binned by size and each bin is blurred once.
* *Particle density* in Settings scales particle counts linearly. Lowering it to 50% saves
  roughly 15–20% of effect render time.

## Measuring on your machine

```bash
python tools/benchmark.py                      # stage timings
python tools/soak_test.py --minutes 10 --webcam 0 --real-vcam   # your webcam + real virtual camera
```

In the app, hover the **FPS** pill for live render, capture, segmentation and virtual-camera
rates, average and max frame time, and dropped-frame counts. The **Latency** pill shows
capture-to-output latency.
