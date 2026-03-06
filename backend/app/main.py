from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, Set

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import settings
from . import db
from .api.routes import router as api_router
from .ingest.worker import ingest_once, ingest_forever

logger = logging.getLogger(__name__)


class WSManager:
    def __init__(self) -> None:
        self._clients: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        async with self._lock:
            clients = list(self._clients)
        for ws in clients:
            try:
                await ws.send_json(message)
            except Exception:
                # drop broken client silently
                await self.disconnect(ws)


ws_manager = WSManager()

app = FastAPI(title="GDELT Sentiment Visualizer API", version="1.0.0")

origins_raw = settings.cors_origins.strip() if settings.cors_origins else ""
if origins_raw == "*" or origins_raw == "":
    allow_origins = ["*"]
    allow_credentials = False
else:
    allow_origins = [o.strip() for o in origins_raw.split(",") if o.strip()]
    allow_credentials = True

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.websocket("/ws/updates")
async def ws_updates(ws: WebSocket):
    """
    Near-real-time updates (batch ingested / ingest error).
    Client should send an occasional message (e.g. "ping") to keep the socket alive.
    """
    await ws_manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        await ws_manager.disconnect(ws)
    except Exception:
        await ws_manager.disconnect(ws)


@app.on_event("startup")
async def startup() -> None:
    db.init_db()

    # Mount frontend build last, so /api and /ws keep priority
    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.exists() and not getattr(app.state, "static_mounted", False):
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
        app.state.static_mounted = True

    async def _initial_ingest() -> None:
        try:
            await ingest_once(broadcast=ws_manager.broadcast)
        except Exception:
            logger.exception("Initial ingest failed")

    async def _ingest_loop() -> None:
        try:
            await ingest_forever(broadcast=ws_manager.broadcast)
        except Exception:
            logger.exception("Ingest loop terminated unexpectedly")

    # Run initial ingest in background so startup readiness is not blocked.
    asyncio.create_task(_initial_ingest())
    asyncio.create_task(_ingest_loop())
