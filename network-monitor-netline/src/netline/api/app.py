"""API FastAPI con WebSockets para el dashboard en tiempo real."""

import asyncio
import json
from pathlib import Path
from typing import Set

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from netline.monitor.bandwidth import BandwidthMonitor
from netline.monitor.discovery import DeviceDiscovery
from netline.monitor.ping import PingMonitor

app = FastAPI(title="Netline Monitor", version="0.1.0")

# ── Instancias de monitores ────────────────────────────────────────────────
ping_monitor = PingMonitor()
bandwidth_monitor = BandwidthMonitor()
device_discovery = DeviceDiscovery()

# ── Rutas estáticas ────────────────────────────────────────────────────────
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# ── Gestión de clientes WebSocket ─────────────────────────────────────────
active_connections: Set[WebSocket] = set()


async def broadcast(data: dict):
    """Envía datos a todos los clientes conectados."""
    if not active_connections:
        return
    message = json.dumps(data)
    dead = set()
    for ws in active_connections:
        try:
            await ws.send_text(message)
        except Exception:
            dead.add(ws)
    active_connections.difference_update(dead)


# ── Background task: recolección de métricas ──────────────────────────────
async def collect_metrics():
    """Loop principal que recolecta y emite métricas cada segundo."""
    while True:
        ping_results = await ping_monitor.ping_all()
        bw_snapshots = bandwidth_monitor.get_snapshot()

        await broadcast({
            "type": "metrics",
            "ping": [r.to_dict() for r in ping_results],
            "bandwidth": [s.to_dict() for s in bw_snapshots],
            "ping_stats": [
                ping_monitor.get_stats(h) for h in ping_monitor.hosts
            ],
        })
        await asyncio.sleep(1)


@app.on_event("startup")
async def startup():
    asyncio.create_task(collect_metrics())


# ── Endpoints HTTP ─────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def index():
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/api/interfaces")
async def get_interfaces():
    return bandwidth_monitor.get_interfaces_info()


@app.get("/api/history/ping/{host}")
async def get_ping_history(host: str):
    return ping_monitor.get_history(host)


@app.get("/api/history/bandwidth/{interface}")
async def get_bandwidth_history(interface: str):
    return bandwidth_monitor.get_history(interface)


@app.post("/api/scan")
async def scan_network():
    devices = await device_discovery.scan()
    return {
        "subnet": device_discovery.detected_subnet,
        "count": len(devices),
        "devices": [d.to_dict() for d in devices],
    }


@app.get("/api/devices")
async def get_devices():
    return {
        "subnet": device_discovery.detected_subnet,
        "devices": device_discovery.devices,
    }


@app.post("/api/hosts")
async def update_hosts(payload: dict):
    hosts = payload.get("hosts", [])
    if hosts:
        ping_monitor.hosts = hosts
        ping_monitor._history = {h: [] for h in hosts}
    return {"hosts": ping_monitor.hosts}


# ── WebSocket ──────────────────────────────────────────────────────────────
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_connections.add(websocket)
    try:
        while True:
            await websocket.receive_text()  # mantiene viva la conexión
    except WebSocketDisconnect:
        active_connections.discard(websocket)
