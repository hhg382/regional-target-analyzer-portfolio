# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

project_root = Path(SPECPATH).parent
backend_root = project_root / "backend"
static_dir = backend_root / "app" / "static"
fixtures_dir = backend_root / "fixtures"

datas = []
if static_dir.exists():
    datas.append((str(static_dir), "backend/app/static"))
datas.append((str(fixtures_dir), "backend/fixtures"))

a = Analysis(
    [str(backend_root / "desktop_entry.py")],
    pathex=[str(project_root), str(backend_root)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "webview",
        "uvicorn",
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "fastapi",
        "sqlalchemy",
        "sqlalchemy.dialects.sqlite",
        "keyring.backends.Windows",
        "platformdirs",
        "openpyxl",
        "pydantic_settings",
        "dotenv",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RegionalTargetAnalyzer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="RegionalTargetAnalyzer",
)
