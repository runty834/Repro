"""Repro — reconoce el CD que suena por la entrada de línea del PC.

Uso:
    Repro.exe                                 # la app empaquetada (ver tools/build_exe.py)
    .venv\\Scripts\\pythonw main.py            # desde el código, en su ventana
    .venv\\Scripts\\python main.py --browser   # en el navegador, con registro en consola
    .venv\\Scripts\\python main.py --levels    # solo muestra niveles (para calibrar)
    --fullscreen                              # arrancar en pantalla completa (F11 alterna)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

from aiohttp import web

from app import APP_NAME
from app.audio import LineIn
from app.config import Config
from app.integrations import Extras
from app.server import build_app
from app.tracker import Tracker

FROZEN = getattr(sys, "frozen", False)  # True dentro de Repro.exe (PyInstaller)
# Archivos de la app (solo lectura): junto al código o dentro del paquete.
ROOT = Path(sys._MEIPASS) if FROZEN else Path(__file__).parent
# Datos del usuario (caché, registro, config.json): en el .exe van a %LOCALAPPDATA%\Repro,
# porque la carpeta del programa puede no ser escribible; desde el código, en la carpeta del proyecto.
DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME if FROZEN else Path(__file__).parent
CACHE = DATA / "cache"
ICON = ROOT / "app" / "static" / "icon.ico"
log = logging.getLogger("main")


def setup_logging() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.FileHandler(CACHE / "app.log", encoding="utf-8")]
    if sys.stdout is not None:  # con pythonw no hay consola
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(name)s  %(message)s",
                        datefmt="%H:%M:%S", handlers=handlers)
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def show_levels(audio: LineIn) -> None:
    print(f"Escuchando '{audio.device_name}'. Ctrl+C para salir.")
    audio.start()
    try:
        while True:
            db = audio.level_db()
            bar = "#" * max(0, int((db + 90) / 2))
            print(f"\r{db:6.1f} dB  {bar:<45}", end="", flush=True)
            time.sleep(0.2)
    except KeyboardInterrupt:
        print()
    finally:
        audio.stop()


class ServerThread(threading.Thread):
    """Corre el servidor aiohttp en segundo plano (la ventana necesita el hilo principal)."""

    def __init__(self, app: web.Application, port: int) -> None:
        super().__init__(daemon=True)
        self.app, self.port = app, port
        self.ready = threading.Event()
        self.error: BaseException | None = None
        self.loop = asyncio.new_event_loop()
        self._runner: web.AppRunner | None = None

    def run(self) -> None:
        asyncio.set_event_loop(self.loop)
        try:
            self._runner = web.AppRunner(self.app)
            self.loop.run_until_complete(self._runner.setup())
            site = web.TCPSite(self._runner, "127.0.0.1", self.port)
            self.loop.run_until_complete(site.start())
        except BaseException as exc:
            self.error = exc
            self.ready.set()
            return
        self.ready.set()
        self.loop.run_forever()
        self.loop.run_until_complete(self._runner.cleanup())
        self.loop.close()

    def stop(self) -> None:
        if self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        self.join(timeout=5)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--device", default="Line In", help="parte del nombre del dispositivo de entrada")
    # Ruido de fondo medido en Line In: -77 a -86 dB. Con -70 un CD flojo no "se corta".
    parser.add_argument("--threshold", type=float, default=-70.0, help="umbral de silencio en dBFS")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--browser", action="store_true", help="usar el navegador en vez de ventana propia")
    parser.add_argument("--fullscreen", action="store_true", help="arrancar en pantalla completa")
    parser.add_argument("--levels", action="store_true", help="solo mostrar el nivel de entrada")
    args = parser.parse_args()

    setup_logging()
    if sys.platform == "win32":
        # Identidad propia en la barra de tareas: agrupa la ventana con su ícono, no con Python.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_NAME}.App")
    try:
        audio = LineIn(args.device)
    except RuntimeError as exc:
        log.error("%s", exc)
        sys.exit(str(exc))

    if args.levels:
        show_levels(audio)
        return

    config = Config(DATA / "config.json")
    tracker = Tracker(audio, args.threshold, CACHE)
    server = ServerThread(build_app(tracker, Extras(tracker, config)), args.port)
    server.start()
    server.ready.wait()
    if server.error:
        log.error("No se pudo arrancar en el puerto %d (¿ya está abierta la app?): %s",
                  args.port, server.error)
        sys.exit(1)
    url = f"http://127.0.0.1:{args.port}/"
    log.info("App lista en %s", url)

    if args.browser:
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    else:
        import webview

        class WindowApi:
            """Funciones que la interfaz puede llamar (window.pywebview.api.*)."""

            def toggle_fullscreen(self) -> None:
                webview.windows[0].toggle_fullscreen()

        webview.create_window(
            APP_NAME, url + ("#full" if args.fullscreen else ""), js_api=WindowApi(), width=1280, height=800,
            min_size=(720, 520), background_color="#0b0b0e", maximized=not args.fullscreen,
            fullscreen=args.fullscreen,
        )
        # Ícono propio en la ventana y en la barra de tareas (si no, sale el de Python).
        webview.start(private_mode=False, icon=str(ICON))  # bloquea hasta cerrar la ventana
    server.stop()


if __name__ == "__main__":
    main()
