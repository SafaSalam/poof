# PyInstaller spec: build a standalone Windows app with  pyinstaller poof.spec
# (run build_windows.bat for the full sequence)
import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

datas = [("poof/assets/models/*.tflite", "poof/assets/models")]
datas += collect_data_files("mediapipe")
binaries = collect_dynamic_libs("mediapipe") + collect_dynamic_libs("pyvirtualcam")

a = Analysis(["poof/__main__.py"], pathex=["."], binaries=binaries, datas=datas,
             hiddenimports=["pynput.keyboard._win32", "pynput.mouse._win32", "pygrabber.dshow_graph"],
             excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "matplotlib", "tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="POOF", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="POOF")
