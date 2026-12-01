# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller --onedir specification for RoomStage Lite (全屋声场青春版)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

project_root = Path(SPECPATH).resolve()

datas = [
    (str(project_root / "roomstage" / "web"), "roomstage/web"),
    (str(project_root / "assets" / "icon.ico"), "assets"),
]
binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "websockets",
    "websockets.legacy",
    "websockets.legacy.server",
    "pystray._win32",
    "pycaw",
    "comtypes",
    "comtypes.stream",
    "zeroconf._utils.ipaddress",
    "zeroconf._handlers.answers",
    "scipy.signal",
    "scipy.fft",
]

# Collect packages that carry native DLLs or dynamic plugin modules on Windows
for pkg in ("webview", "pythonnet", "clr_loader", "pyaudiowpatch", "winrt"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

for subpkg in ("zeroconf", "cryptography"):
    try:
        hiddenimports += collect_submodules(subpkg)
    except Exception:
        pass

a = Analysis(
    [str(project_root / "main.py")],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=list(dict.fromkeys(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "pytest",
        "IPython",
        "jupyter",
        "notebook",
        "sphinx",
        "setuptools",
        "torch",
        "torchvision",
        "torchaudio",
        "triton",
        "onnx",
        "onnxruntime",
        "tensorflow",
        "pandas",
        "pyarrow",
        "sympy",
        "sklearn",
        "cv2",
        "lxml",
        "traitlets",
        "jedi",
        "pygments",
        "babel",
        "tornado",
        "zmq",
        "PyQt5",
        "PyQt6",
        "PySide2",
        "PySide6",
        "wx",
        "scipy.tests",
        "numpy.tests",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RoomStageLite",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(project_root / "assets" / "icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="RoomStageLite",
)
