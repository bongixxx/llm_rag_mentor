# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec для сборки десктопного клиента «Аргумент» (onedir)."""
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
FRONTEND_DIST = ROOT / "desktop" / "frontend" / "dist"
DEFAULTS_JSON = Path(SPECPATH).resolve() / "desktop_defaults.json"
ICON_PATH = Path(SPECPATH).resolve() / "argument.ico"

datas = []
binaries = []
hiddenimports = []

# Встраиваем собранный React-фронтенд
if FRONTEND_DIST.exists():
    datas.append((str(FRONTEND_DIST), "desktop/frontend/dist"))

# Опционально встраиваем начальный адрес сервера (передаётся через build_installer.ps1 -ServerUrl)
if DEFAULTS_JSON.exists():
    datas.append((str(DEFAULTS_JSON), "."))

# Пакеты с нативными DLL/данными, критичные для WebView2 и парсеров Office/PDF
for pkg in ("webview", "pythonnet", "clr_loader", "docx", "pptx", "openpyxl", "fitz", "pymupdf", "pymupdf4llm"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

for pkg in ("uvicorn", "fastapi", "starlette", "pydantic", "anyio", "multipart"):
    try:
        hiddenimports += collect_submodules(pkg)
        datas += collect_data_files(pkg)
    except Exception:
        pass

hiddenimports += [
    "sqlite3",
    "requests",
    "numpy",
    "config",
    "rag",
    "hybrid",
    "prompts",
    "textmatch",
    "history",
    "mentor",
    "convert_course",
    "parsers",
    "parsers.common",
    "parsers.docx_parser",
    "parsers.pdf_parser",
    "parsers.pptx_parser",
    "parsers.xlsx_parser",
    "desktop",
    "desktop.config_store",
    "desktop.sync",
    "desktop.quiz_gen",
    "desktop.local_api",
]

excludes = [
    "server",
    "tests",
    "pytest",
    "tkinter",
    "matplotlib",
    "scipy",
    "IPython",
    "jupyter",
]

a = Analysis(
    [str(ROOT / "run_desktop.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Argument",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon=str(ICON_PATH) if ICON_PATH.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Argument",
)
