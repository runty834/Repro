"""Servidor local: sirve la interfaz, el estado y los ajustes de ListenBrainz."""

from __future__ import annotations

import asyncio
import contextlib
import webbrowser
from pathlib import Path

from aiohttp import web

from .integrations import Extras
from .tracker import Tracker

STATIC = Path(__file__).parent / "static"


@web.middleware
async def only_from_app(request: web.Request, handler):
    # Las acciones (POST) exigen una cabecera propia: otra web abierta en el navegador
    # no puede mandarla sin permiso CORS, así que no puede tocar tus ajustes.
    if request.method == "POST" and request.headers.get("X-App") != "repro":
        raise web.HTTPForbidden()
    return await handler(request)


def build_app(tracker: Tracker, extras: Extras) -> web.Application:
    app = web.Application(middlewares=[only_from_app])

    async def index(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    async def state(_request: web.Request) -> web.Response:
        data = {**tracker.snapshot(), **extras.snapshot()}
        return web.json_response(data, headers={"Cache-Control": "no-store"})

    async def listenbrainz_action(request: web.Request) -> web.Response:
        action = request.match_info["action"]
        body = await request.json() if request.can_read_body else {}
        lb = extras.listenbrainz
        try:
            if action == "connect":
                await lb.connect(body.get("token", ""))
            elif action == "token_page":
                webbrowser.open(lb.TOKEN_PAGE)  # en el navegador del sistema
            elif action == "disconnect":
                lb.disconnect()
            elif action == "enabled":
                lb.set_enabled(bool(body.get("enabled")))
            else:
                raise web.HTTPNotFound()
        except web.HTTPException:
            raise
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc), **lb.status()}, status=400)
        return web.json_response({"ok": True, **lb.status()})

    async def clear_history(_request: web.Request) -> web.Response:
        tracker.clear_history()
        return web.json_response({"ok": True})

    async def start_background(app: web.Application) -> None:
        tracker.audio.start()
        app["tasks"] = [asyncio.create_task(tracker.run()), asyncio.create_task(extras.run())]

    async def stop_background(app: web.Application) -> None:
        for task in app["tasks"]:
            task.cancel()
        for task in app["tasks"]:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        tracker.audio.stop()
        await extras.close()
        await tracker.close()

    app.router.add_get("/", index)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/listenbrainz/{action}", listenbrainz_action)
    app.router.add_post("/api/history/clear", clear_history)
    app.router.add_static("/static", STATIC)
    app.on_startup.append(start_background)
    app.on_cleanup.append(stop_background)
    return app
