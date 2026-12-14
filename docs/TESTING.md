# Testing

```bash
python -m pytest -q          # 57 tests
python tools/soak_test.py --minutes 10
```

The suite runs headless (Qt uses the `offscreen` platform). Real-segmentation tests use
MediaPipe's public-domain `portrait.jpg` test asset, downloaded once into the cache (they skip
when offline). No photo of a person is stored in the repository.

## What is tested

| Requirement | Tests | How |
|---|---|---|
| **Normal webcam feed** | `test_camera.py::test_captures_frames_and_mirrors`, `test_pipeline.py` | Camera thread delivers frames into the latest-frame slot, mirroring, actual-size detection; full threaded pipeline renders at >20 fps |
| **Segmentation in different lighting** | `test_segmentation.py::test_robust_to_lighting[*]` | Real MediaPipe model on a real portrait under 7 relightings, scored by mask IoU against the original (results below) |
| Segmentation quality | `test_detects_person`, `test_temporal_smoothing_reduces_flicker`, `test_guided_filter_follows_edges` | Person/background regions, frame-to-frame flicker under heavy sensor noise (smoothed < raw), guided filter snapping a misplaced mask edge to the true image edge |
| **Person disappearing** | `test_effects.py::test_effect_runs_to_completion_with_valid_frames[*-out]`, `test_invisible_output_contains_no_person`, `test_pipeline.py::test_end_to_end_effects_reach_virtual_camera` | Every exit effect starts with the person visible and ends at alpha 0. Invisible output contains only background. End-to-end: the person's pixels are gone from the virtual-camera frame |
| **Person reappearing** | `test_effects.py::…[*-in]`, end-to-end portal entrance | Every entrance starts at alpha ≈ 0 and ends at exactly 1 |
| **Repeated effect triggers** | `test_state_machine.py::test_repeated_triggers_many_cycles`, `test_conflicting_triggers_are_rejected`, `test_random_picks_correct_direction_and_varies` | 30 back-to-back cycles through all effects. Triggers during an effect are rejected (no overlap). RANDOM never repeats |
| Cancel / reset | `test_cancel_restores_previous_state_and_reset`, `test_ui.py` | ESC restores the previous state. RESET returns to IDLE |
| Frame-rate independence | `test_duration_is_frame_rate_independent[*]`, `test_motion_is_frame_rate_independent`, `test_huge_dt_is_clamped` | Same wall-clock duration at 15 and 30 fps. Particle motion converges across 15/30/60 fps. Stalls are clamped |
| **Camera disconnections** | `test_camera.py::test_disconnect_and_reconnect`, `test_open_exception_is_survived`, `test_pipeline.py::test_virtual_camera_survives_camera_disconnect` | Device dies mid-stream, then fails to reopen, then returns: status goes LIVE → DISCONNECTED → LIVE. Driver exceptions are survived. The virtual camera keeps streaming during the outage |
| **Virtual camera output** | `test_vcam.py` | Continuous paced output that repeats the last frame when nothing new arrives, resizing, a helpful error when no driver exists, the real `pyvirtualcam` failing gracefully without a driver (preview-only fallback) |
| Background modes | `test_background.py`, `test_pipeline.py::test_background_modes_render` | Clean plate learns and fills holes without the person's colour, adapts as the person moves. All 5 modes render during effects |
| Rehearsal | `test_pipeline.py::test_rehearsal_does_not_touch_live_output` | Rehearsed effects show in the preview only. The audience state is unchanged |
| UI | `test_ui.py` | The real `MainWindow` builds, effect cards, EXIT/RESET, hotkey dispatch (POOF, cancel), view toggles and rehearsal all drive the pipeline |
| **Sustained operation (10 min)** | `tools/soak_test.py` | Full threaded pipeline with real segmentation and an effect every 4 s (results below) |

## Segmentation under different lighting

Real MediaPipe selfie segmenter, 1280×720, IoU of the mask under each lighting change versus
the unmodified frame (test threshold 0.90):

| Lighting | IoU |
|---|---|
| Dim (45% exposure) | 0.978 |
| Very dim (30%) + sensor noise | 0.965 |
| Bright (150%) | 0.991 |
| Warm tungsten white balance | 0.991 |
| Cool daylight white balance | 0.951 |
| Low contrast (gamma 0.6) | 0.995 |
| High contrast (gamma 1.6) | 0.996 |

## 10-minute soak test

`python tools/soak_test.py --minutes 10` at 1280×720 @ 30 fps on a 4-vCPU cloud VM: real
`CameraManager` reading a looping photo, real MediaPipe segmentation, an effect triggered every
4 s for the whole run (so an effect is animating nearly all the time, the worst case),
virtual-camera output thread into a counting sink.

- duration: 10.0 min, effects completed: 149, rejected triggers: 0
- virtual-camera frames sent: 18093 (30.0 fps average, started=True)
- render fps: median 27.4, 5th pct 23.7
- vcam fps: median 30.0, 5th pct 30.0
- latency (capture→output): median 59 ms, 95th pct 89 ms
- RSS: 247 MB → 316 MB
- frames rendered: 16413, camera reconnects: 0, segmentation error: none

Per-minute log:

```
 1.0 min | render  27.3 fps (32.5 ms avg,  48.0 max) | vcam  30.0 fps | seg  30.1 fps (16.1 ms) | latency    49 ms | effects 15 | RSS    309 MB
 2.0 min | render  26.3 fps (28.8 ms avg,  51.2 max) | vcam  30.0 fps | seg  30.1 fps (15.8 ms) | latency    24 ms | effects 30 | RSS    317 MB
 3.0 min | render  27.9 fps (27.7 ms avg,  55.4 max) | vcam  30.0 fps | seg  30.1 fps (19.3 ms) | latency    46 ms | effects 45 | RSS    320 MB
 4.0 min | render  25.9 fps (35.3 ms avg,  57.7 max) | vcam  30.0 fps | seg  30.1 fps (15.7 ms) | latency    26 ms | effects 60 | RSS    315 MB
 5.0 min | render  28.3 fps (30.7 ms avg,  44.8 max) | vcam  30.0 fps | seg  30.1 fps (16.1 ms) | latency    41 ms | effects 75 | RSS    315 MB
 6.0 min | render  26.4 fps (29.0 ms avg,  51.4 max) | vcam  30.0 fps | seg  30.0 fps (15.4 ms) | latency    26 ms | effects 90 | RSS    315 MB
 7.0 min | render  30.2 fps (24.4 ms avg,  35.3 max) | vcam  30.0 fps | seg  30.0 fps (15.7 ms) | latency    45 ms | effects 105 | RSS    303 MB
 8.0 min | render  27.0 fps (34.3 ms avg,  46.6 max) | vcam  30.0 fps | seg  30.0 fps (15.4 ms) | latency    49 ms | effects 120 | RSS    317 MB
 9.0 min | render  26.8 fps (32.4 ms avg,  50.3 max) | vcam  30.1 fps | seg  30.0 fps (15.6 ms) | latency    55 ms | effects 135 | RSS    303 MB
```

**Reading the numbers:**
- The virtual camera delivered a constant **30.0 fps** (5th percentile 30.0) for the full 10 minutes.
- Rendering averaged ~27 fps because an effect was on screen almost continuously. When a
  render frame runs late, the output thread repeats the previous frame, so the meeting stream
  never stutters. With no effect playing, rendering is nearly free (see PERFORMANCE.md).
- 149 effects completed, 0 triggers were rejected, and there were 0 errors.
- Memory rose during the first minute while models, noise textures and buffers warmed up
  (247 → ~310 MB), then stayed flat between 303 and 320 MB for the remaining nine minutes, with no leak.


## What needs a real machine

The container these results come from has no webcam and no virtual-camera kernel driver, so
two things were exercised with stand-ins: frames came from a looping photo through the real
`CameraManager` (`--dev-source` / `LoopingFileSource`), and virtual-camera frames went to a
counting sink through the real output thread. The *missing-driver* path was tested against
the real `pyvirtualcam`. On your machine, verify the last mile with:

```bash
python tools/soak_test.py --minutes 10 --webcam 0 --real-vcam
python tools/record_demo.py --camera 0          # records a real demo of all four effects
```

then select the virtual camera in Zoom, Meet or Teams.
