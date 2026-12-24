"""
Habit Pulse — Standalone Cloud Sync Relay Server (Cross-Network 4G/Wi-Fi Sync)
Zero external dependencies (Python 3.10+ standard library only).
Deploy free on Render, Railway, Fly.io, or any VPS.

Env vars:
  PORT      : HTTP port (default 8787)
  SYNC_PIN  : Shared secret PIN required in X-Sync-Pin header (default "123456")
  DATA_DIR  : Directory where per-device JSON snapshots are stored (default "./sync_data")
"""

import json
import os
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", "8787"))
SYNC_PIN = os.environ.get("SYNC_PIN", "123456").strip()
DATA_DIR = Path(os.environ.get("DATA_DIR", str(Path(__file__).parent / "sync_data")))
DEVICES_DIR = DATA_DIR / "devices"
DEVICES_DIR.mkdir(parents=True, exist_ok=True)

_LOCK = threading.RLock()


def safe_device_filename(device_id: str) -> Path:
    clean = "".join(c for c in device_id if c.isalnum() or c in ("-", "_"))[:64]
    if not clean:
        raise ValueError("Invalid device_id")
    return DEVICES_DIR / f"{clean}.json"


def save_device_snapshot(payload: Dict[str, Any]) -> Dict[str, Any]:
    dev = payload.get("device") or {}
    dev_id = str(dev.get("device_id") or "").strip()
    if not dev_id:
        raise ValueError("Missing device.device_id")

    now = time.time()
    snapshot = {
        "schema_version": 2,
        "updated_at": now,
        "device": {
            "device_id": dev_id,
            "device_name": str(dev.get("device_name") or dev_id),
            "platform": str(dev.get("platform") or "unknown").lower(),
            "active_app": str(dev.get("active_app") or ""),
            "active_title": str(dev.get("active_title") or ""),
            "today_total_sec": float(dev.get("today_total_sec") or 0.0),
            "habits_count": len(payload.get("habits") or []),
            "last_seen": now,
        },
        "habits": payload.get("habits") or [],
        "today_usage": payload.get("today_usage") or [],
        "sessions": payload.get("sessions") or [],
        "habit_sessions": payload.get("habit_sessions") or [],
        "habits_full_sync": bool(payload.get("habits_full_sync", True)),
    }

    target = safe_device_filename(dev_id)
    tmp = target.with_suffix(".json.tmp")
    with _LOCK:
        tmp.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
    return snapshot


def load_all_snapshots() -> List[Dict[str, Any]]:
    snaps: List[Dict[str, Any]] = []
    with _LOCK:
        for fp in DEVICES_DIR.glob("*.json"):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("device"):
                    snaps.append(data)
            except Exception:
                continue
    return snaps


def build_pull_bundle() -> Dict[str, Any]:
    now = time.time()
    snaps = load_all_snapshots()
    devices: List[Dict[str, Any]] = []
    habits: List[Dict[str, Any]] = []
    today_usage: List[Dict[str, Any]] = []
    sessions: List[Dict[str, Any]] = []
    habit_sessions: List[Dict[str, Any]] = []

    for snap in snaps:
        dev = dict(snap.get("device") or {})
        last_seen = float(dev.get("last_seen") or snap.get("updated_at") or 0.0)
        dev["is_online"] = (now - last_seen) < 180
        dev["is_local"] = False
        devices.append(dev)

        for h in snap.get("habits") or []:
            habits.append(h)
        for u in snap.get("today_usage") or []:
            today_usage.append(u)
        for s in snap.get("sessions") or []:
            sessions.append(s)
        for hs in snap.get("habit_sessions") or []:
            habit_sessions.append(hs)

    devices.sort(key=lambda x: float(x.get("last_seen") or 0.0), reverse=True)
    sessions.sort(key=lambda x: float(x.get("start_ts") or 0.0), reverse=True)
    habit_sessions.sort(key=lambda x: float(x.get("start_ts") or 0.0), reverse=True)
    today_usage.sort(key=lambda x: float(x.get("total_sec") or 0.0), reverse=True)

    return {
        "server_mode": "cloud_relay",
        "server_ts": now,
        "devices": devices,
        "habits": habits,
        "today_usage": today_usage,
        "sessions": sessions[:250],
        "habit_sessions": habit_sessions[:250],
        "snapshots": snaps,
    }


class RelayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Sync-Pin")

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _check_pin(self, qs: Dict[str, List[str]], body: Dict[str, Any] = None) -> bool:
        if not SYNC_PIN:
            return True
        provided = (
            self.headers.get("X-Sync-Pin")
            or (qs.get("pin", [""])[0] if qs else "")
            or (str(body.get("pin") or "") if body else "")
        ).strip()
        return provided == SYNC_PIN

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._cors()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path in ("/", "/health"):
            self._send_json({"ok": True, "service": "Habit Pulse Cloud Sync Relay", "devices": len(load_all_snapshots())})
            return

        if parsed.path == "/api/sync/pull":
            if not self._check_pin(qs):
                self._send_json({"error": "Sai mã PIN đồng bộ (X-Sync-Pin)."}, status=401)
                return
            self._send_json(build_pull_bundle())
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        length = int(self.headers.get("Content-Length", "0") or "0")
        body: Dict[str, Any] = {}
        if length > 0:
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                self._send_json({"error": "Invalid JSON body"}, status=400)
                return

        if parsed.path == "/api/sync/push":
            if not self._check_pin(qs, body):
                self._send_json({"error": "Sai mã PIN đồng bộ (X-Sync-Pin)."}, status=401)
                return
            try:
                snap = save_device_snapshot(body)
                pull = build_pull_bundle()
                self._send_json({
                    "ingest": {"ok": True, "device_id": snap["device"]["device_id"]},
                    "pull": pull,
                })
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), RelayHandler)
    print(f"Habit Pulse Cloud Sync Relay listening on http://{HOST}:{PORT}")
    print(f"Data directory: {DATA_DIR}")
    server.serve_forever()


if __name__ == "__main__":
    main()
