"""Empaqueta Repro como una app de Windows que no necesita Python instalado.

Uso (desde la carpeta del proyecto):
    .venv\\Scripts\\python -m pip install pyinstaller
    .venv\\Scripts\\python tools\\build_exe.py

Resultado: dist\\Repro\\Repro.exe (con su carpeta _internal al lado). Para compartirla,
comprime la carpeta dist\\Repro entera.
"""

from __future__ import annotations

import sys
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import APP_NAME, APP_VERSION  # noqa: E402

BUILD = ROOT / "build"


def version_file() -> Path:
    """Metadatos del .exe: Windows muestra FileDescription como nombre de la app."""
    nums = (APP_VERSION.split(".") + ["0", "0", "0", "0"])[:4]
    tup = ", ".join(str(int(n)) for n in nums)
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({tup}), prodvers=({tup})),
  kids=[
    StringFileInfo([StringTable('040A04B0', [
      StringStruct('CompanyName', '{APP_NAME}'),
      StringStruct('FileDescription', '{APP_NAME}'),
      StringStruct('FileVersion', '{APP_VERSION}'),
      StringStruct('InternalName', '{APP_NAME}'),
      StringStruct('OriginalFilename', '{APP_NAME}.exe'),
      StringStruct('ProductName', '{APP_NAME}'),
      StringStruct('ProductVersion', '{APP_VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1034, 1200])])
  ]
)
"""
    BUILD.mkdir(exist_ok=True)
    path = BUILD / "version_info.txt"
    path.write_text(text, encoding="utf-8")
    return path


def main() -> None:
    sep = ";"  # separador de --add-data en Windows
    PyInstaller.__main__.run([
        str(ROOT / "main.py"),
        "--name", APP_NAME,
        "--onedir",               # arranca rápido y da menos falsos positivos de antivirus que --onefile
        "--windowed",             # sin consola
        "--noconfirm",
        "--clean",
        "--icon", str(ROOT / "app" / "static" / "icon.ico"),
        "--version-file", str(version_file()),
        "--add-data", f"{ROOT / 'app' / 'static'}{sep}app/static",
        # Paquetes que PyInstaller no descubre solo:
        "--collect-all", "winrt",          # espacios de nombres winrt.windows.* (panel multimedia)
        "--collect-all", "shazamio",
        "--collect-all", "shazamio_core",
        "--collect-all", "webview",
        "--hidden-import", "clr",          # pythonnet, que usa pywebview en Windows
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(BUILD),
        "--specpath", str(BUILD),
    ])
    print(f"\nListo: {ROOT / 'dist' / APP_NAME / (APP_NAME + '.exe')}")


if __name__ == "__main__":
    main()
