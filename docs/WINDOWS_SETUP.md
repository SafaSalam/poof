# Installing POOF! on Windows 10 / 11

## 1. Install Python

Install **Python 3.10, 3.11 or 3.12 (64-bit)** from <https://www.python.org/downloads/windows/>.
On the first installer screen tick **"Add python.exe to PATH"**.

> MediaPipe publishes Windows wheels for these versions. If `pip install mediapipe` fails,
> you're probably on a too-new Python. Install 3.12 alongside it and use `py -3.12`.

## 2. Install the virtual camera driver (one time)

POOF! sends video through a virtual webcam driver. The easiest is the one bundled with OBS:

1. Download and install **OBS Studio 28 or newer** from <https://obsproject.com>.
   The installer registers the **"OBS Virtual Camera"** DirectShow device.
2. That's it. You do **not** need to keep OBS running. If you do run OBS, don't press
   *Start Virtual Camera* in OBS at the same time, because only one app can drive the device.

Alternative: **Unity Capture** (<https://github.com/schellingb/UnityCapture>). Run its
`Install.bat` as administrator, then choose *Unity Capture* as the driver in POOF! settings.

## 3. Get POOF! and install dependencies

Open **PowerShell** in the folder where you want POOF!:

```powershell
git clone https://github.com/SafaSalam/poof.git
cd poof
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

(If PowerShell blocks `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once,
or use `.venv\Scripts\activate.bat` from `cmd`.)

## 4. Run

```powershell
python -m poof
```

or double-click `run_poof.bat`. Windows may ask for camera access: allow it under
**Settings → Privacy & security → Camera → "Let desktop apps access your camera"**.

## 5. Use it in a meeting

1. In POOF!, check the **Webcam** pill is green and you appear in the preview.
   If the wrong camera opens, pick yours in ⚙ Settings → Webcam. Don't pick a device
   marked *(virtual)*.
2. Click **▶ START VIRTUAL CAMERA**. The *Virtual cam* pill shows **ON AIR**.
3. In **Zoom**: Settings → Video → Camera → **OBS Virtual Camera**.
   In **Google Meet**: ⋮ → Settings → Video → Camera → **OBS Virtual Camera**.
   In **Microsoft Teams**: ··· → Settings → Devices → Camera → **OBS Virtual Camera**.
4. Trigger effects from POOF!'s buttons or with the hotkeys. System-wide hotkeys work while
   the meeting window has focus:

| Shortcut | Action |
|---|---|
| `Ctrl+Shift+P` | POOF! disappearance |
| `Ctrl+Shift+E` | Dramatic (portal) entrance |
| `Ctrl+Shift+R` | Random effect (exit if visible, entrance if invisible) |
| `Ctrl+Shift+X` / `Ctrl+Shift+N` | Exit / enter with the selected effect |
| `Esc` (POOF! focused) | Cancel the running effect |

> **Tip:** Zoom/Teams mirror *your own* self-view but not what others see. Leave POOF!'s
> *Mirror image* on for a natural preview; participants see you correctly either way.

> **Want to vanish without a trace?** With the *Original* background, step out of frame,
> click **Capture clean plate**, wait 3 seconds, and come back. POOF! now knows the empty room.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Virtual camera unavailable" dialog | Install OBS Studio 28+, restart POOF!. Make sure OBS's own virtual camera isn't running. POOF! keeps working in preview-only mode meanwhile. |
| Meeting app doesn't list *OBS Virtual Camera* | Restart the meeting app *after* installing OBS. The browser version of Meet needs a browser restart. |
| Meeting shows a black or frozen image | Start the virtual camera in POOF! **before** selecting it in the meeting app, or re-select it. |
| Webcam pill red / "Camera 0 unavailable" | Another app (Zoom itself!) may be holding the real webcam. Make sure the meeting app is set to the virtual camera, not your webcam. Then pick the right device in settings. |
| Global hotkeys don't fire | Some games and anti-cheat tools block keyboard hooks. In-app shortcuts still work. Untick and re-tick *System-wide hotkeys* to restart the listener. |
| Low FPS | Use 1280×720 or 960×540 output, keep the *Fast* segmentation model, and lower *Particle density*. |
| `ImportError: DLL load failed` for mediapipe | Install the latest **Microsoft Visual C++ Redistributable (x64)**. |

## Optional: build a standalone `.exe`

```bat
build_windows.bat
```

This creates `dist\POOF\POOF.exe`, a folder you can zip and copy to other PCs. OBS still has
to be installed on each PC for the virtual camera driver.
