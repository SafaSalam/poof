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

_Results are being recorded and will be added here; see the latest commit._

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
