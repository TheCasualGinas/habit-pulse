import json
import mimetypes
import queue
import signal
import threading
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from app_config import (
    APP_VERSION,
    SERVER_HOST,
    SERVER_PORT,
    generate_sync_pin,
    get_data_dir,
    get_lan_ips,
    get_static_dir,
    is_frozen,
)
from db import Database
from startup import is_autostart_enabled, set_autostart
from sync_engine import CrossNetworkSyncEngine
from tracker import ActivityTracker, launch_app, list_running_window_apps
from updater import UpdateManager


class EventBroadcaster:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: List[queue.Queue] = []

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=10)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def publish(self, payload: Dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False)
        with self._lock:
            dead: List[queue.Queue] = []
            for q in self._subscribers:
                try:
                    if q.full():
                        try:
                            q.get_nowait()
                        except queue.Empty:
                            pass
                    q.put_nowait(data)
                except Exception:
                    dead.append(q)
            for q in dead:
                if q in self._subscribers:
                    self._subscribers.remove(q)


class AppContext:
    def __init__(
        self,
        on_show_window: Optional[Callable[[], None]] = None,
        on_quit_app: Optional[Callable[[], None]] = None,
    ) -> None:
        self.db = Database()
        self.broadcaster = EventBroadcaster()
        self.on_show_window = on_show_window
        self.on_quit_app = on_quit_app
        self.updater = UpdateManager(
            get_feed_url=lambda: self.db.get_setting("update_feed_url", ""),
            on_request_exit=self._handle_update_exit,
        )
        self.tracker = ActivityTracker(self.db, on_tick=self._on_tracker_tick)
        self.sync_engine = CrossNetworkSyncEngine(
            self.db,
            self.tracker,
            on_synced=lambda: self.broadcaster.publish(self.build_full_state(device_id="all")),
        )
        self._tick_counter = 0

    def _handle_update_exit(self) -> None:
        self.stop()
        if self.on_quit_app:
            self.on_quit_app()

    def start(self) -> None:
        self.tracker.start()
        self.sync_engine.start()

    def stop(self) -> None:
        self.sync_engine.stop()
        self.tracker.stop()

    def get_sync_info(self) -> Dict[str, Any]:
        ips = get_lan_ips()
        return {
            "local_device_id": self.db.local_device_id,
            "local_device_name": self.db.local_device_name,
            "port": SERVER_PORT,
            "lan_urls": [f"http://{ip}:{SERVER_PORT}" for ip in ips],
            "primary_url": f"http://{ips[0]}:{SERVER_PORT}",
            "sync_pin": self.db.get_setting("sync_pin", ""),
            "syncthing_dir": self.db.get_setting("syncthing_dir", ""),
            "cloud_sync_url": self.db.get_setting("cloud_sync_url", ""),
            "cloud_sync_pin": self.db.get_setting("cloud_sync_pin", ""),
            "status": self.sync_engine.get_status(),
        }

    def get_system_info(self) -> Dict[str, Any]:
        return {
            "version": APP_VERSION,
            "autostart": is_autostart_enabled(),
            "is_frozen": is_frozen(),
            "data_dir": str(get_data_dir()),
            "sync": self.get_sync_info(),
            "update": self.updater.get_status(),
        }

    def build_full_state(self, date_str: str = "", device_id: str = "all") -> Dict[str, Any]:
        target_date = date_str or date.today().strftime("%Y-%m-%d")
        live = self.tracker.get_live_state()
        running_timers = self.tracker.get_running_habit_timers()
        return {
            "live": live,
            "devices": self.db.list_devices(target_date),
            "local_device_id": self.db.local_device_id,
            "selected_device_id": device_id or "all",
            "player": self.db.get_player_stats(running_habit_timers=running_timers, device_id=device_id),
            "habits": self.db.get_habits_with_progress(running_habit_timers=running_timers, device_id=device_id),
            "today_usage": self.db.get_app_usage_summary(target_date, device_id=device_id),
            "habit_sessions": self.db.get_habit_sessions(date_str=target_date, device_id=device_id, limit=150),
            "sessions": self.db.get_sessions(date_str=target_date, device_id=device_id, limit=150),
            "settings": self.db.get_all_settings(),
            "system": self.get_system_info(),
            "today_str": date.today().strftime("%Y-%m-%d"),
        }

    def _on_tracker_tick(self, live_state: Dict[str, Any]) -> None:
        self._tick_counter += 1
        today_str = date.today().strftime("%Y-%m-%d")
        running_timers = self.tracker.get_running_habit_timers()
        payload: Dict[str, Any] = {
            "live": live_state,
            "devices": self.db.list_devices(today_str),
            "local_device_id": self.db.local_device_id,
            "player": self.db.get_player_stats(running_habit_timers=running_timers, device_id="all"),
            "habits": self.db.get_habits_with_progress(running_habit_timers=running_timers, device_id="all"),
            "today_usage": self.db.get_app_usage_summary(today_str, device_id="all"),
            "system": self.get_system_info(),
            "today_str": today_str,
        }
        if self._tick_counter % 2 == 0:
            payload["habit_sessions"] = self.db.get_habit_sessions(date_str=today_str, device_id="all", limit=150)
            payload["sessions"] = self.db.get_sessions(date_str=today_str, device_id="all", limit=150)
        self.broadcaster.publish(payload)


def make_handler(ctx: AppContext):
    static_dir = get_static_dir()

    class HabitPulseHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def handle_one_request(self) -> None:
            try:
                super().handle_one_request()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass

        def _send_cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Sync-Pin")

        def _send_json(self, data: Any, status: int = 200) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except Exception:
                return {}

        def _verify_sync_pin(self, qs: Dict[str, List[str]], body: Optional[Dict[str, Any]] = None) -> bool:
            expected = ctx.db.get_setting("sync_pin", "").strip()
            if not expected:
                return True
            # Localhost UI requests bypass PIN
            client_ip = self.client_address[0] if self.client_address else ""
            if client_ip in ("127.0.0.1", "::1"):
                return True
            provided = (
                self.headers.get("X-Sync-Pin")
                or (qs.get("pin", [""])[0] if qs else "")
                or (str(body.get("pin") or "") if body else "")
            ).strip()
            return provided == expected

        def _serve_static(self, rel_path: str) -> None:
            if not rel_path or rel_path == "/":
                rel_path = "index.html"
            clean = rel_path.lstrip("/")
            full_path = (static_dir / clean).resolve()
            if not str(full_path).startswith(str(static_dir.resolve())) or not full_path.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
                return
            mime, _ = mimetypes.guess_type(str(full_path))
            content = full_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(content)

        def do_OPTIONS(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self._send_cors_headers()
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            if path == "/api/state":
                date_str = qs.get("date", [""])[0]
                dev_id = qs.get("device_id", ["all"])[0]
                self._send_json(ctx.build_full_state(date_str=date_str, device_id=dev_id))
                return

            if path == "/api/devices":
                date_str = qs.get("date", [""])[0] or None
                self._send_json({
                    "devices": ctx.db.list_devices(date_str),
                    "local_device_id": ctx.db.local_device_id,
                })
                return

            if path == "/api/sync/pull":
                if not self._verify_sync_pin(qs):
                    self._send_json({"error": "Sai mã PIN đồng bộ (X-Sync-Pin)."}, status=401)
                    return
                running_timers = ctx.tracker.get_running_habit_timers()
                self._send_json(ctx.db.build_sync_pull_payload(running_habit_timers=running_timers))
                return

            if path == "/api/system":
                self._send_json(ctx.get_system_info())
                return

            if path == "/api/update/status":
                self._send_json(ctx.updater.get_status())
                return

            if path == "/api/stream":
                self.send_response(HTTPStatus.OK)
                self._send_cors_headers()
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()

                sub_q = ctx.broadcaster.subscribe()
                try:
                    initial = json.dumps(ctx.build_full_state(device_id="all"), ensure_ascii=False)
                    self.wfile.write(f"data: {initial}\n\n".encode("utf-8"))
                    self.wfile.flush()

                    while True:
                        try:
                            msg = sub_q.get(timeout=15.0)
                            self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    pass
                finally:
                    ctx.broadcaster.unsubscribe(sub_q)
                return

            if path == "/api/apps":
                running = list_running_window_apps()
                known = ctx.db.get_known_apps()
                merged: Dict[str, Dict[str, Any]] = {}
                for r in running:
                    k = r["process_name"].lower()
                    merged[k] = {
                        "process_name": r["process_name"],
                        "exe_path": r["exe_path"],
                        "sample_title": r["sample_title"],
                        "is_running": True,
                        "total_sec": 0.0,
                    }
                for item in known:
                    k = item["process_name"].lower()
                    if k in merged:
                        merged[k]["total_sec"] = item["total_sec"]
                        if not merged[k]["exe_path"] and item["exe_path"]:
                            merged[k]["exe_path"] = item["exe_path"]
                    else:
                        merged[k] = {
                            "process_name": item["process_name"],
                            "exe_path": item["exe_path"],
                            "sample_title": "",
                            "is_running": False,
                            "total_sec": item["total_sec"],
                        }
                apps = sorted(
                    merged.values(),
                    key=lambda x: (not x["is_running"], -float(x["total_sec"]), x["process_name"].lower()),
                )
                self._send_json({"apps": apps})
                return

            if path == "/api/sessions":
                date_str = qs.get("date", [date.today().strftime("%Y-%m-%d")])[0]
                proc = qs.get("process", [""])[0] or None
                dev_id = qs.get("device_id", ["all"])[0]
                habit_sessions = ctx.db.get_habit_sessions(
                    date_str=date_str, process_name=proc, device_id=dev_id, limit=200
                )
                sessions = ctx.db.get_sessions(
                    date_str=date_str, process_name=proc, device_id=dev_id, limit=200
                )
                self._send_json({
                    "habit_sessions": habit_sessions,
                    "sessions": sessions,
                    "date": date_str,
                })
                return

            self._serve_static(path)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            body = self._read_json_body()

            if path == "/api/sync/push":
                if not self._verify_sync_pin(qs, body):
                    self._send_json({"error": "Sai mã PIN đồng bộ (X-Sync-Pin)."}, status=401)
                    return
                try:
                    ingest = ctx.db.ingest_remote_sync(body)
                    running_timers = ctx.tracker.get_running_habit_timers()
                    pull = ctx.db.build_sync_pull_payload(running_habit_timers=running_timers)
                    # Notify connected UI dashboards immediately
                    ctx.broadcaster.publish(ctx.build_full_state(device_id="all"))
                    self._send_json({"ingest": ingest, "pull": pull})
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, status=400)
                return

            if path == "/api/sync/pin":
                new_pin = str(body.get("sync_pin") or "").strip() or generate_sync_pin()
                ctx.db.set_setting("sync_pin", new_pin)
                self._send_json({"ok": True, "sync": ctx.get_sync_info()})
                return

            if path == "/api/sync/config":
                if "syncthing_dir" in body:
                    ctx.db.set_setting("syncthing_dir", str(body.get("syncthing_dir") or "").strip())
                if "cloud_sync_url" in body:
                    ctx.db.set_setting("cloud_sync_url", str(body.get("cloud_sync_url") or "").strip())
                if "cloud_sync_pin" in body:
                    ctx.db.set_setting("cloud_sync_pin", str(body.get("cloud_sync_pin") or "").strip())
                self._send_json({"ok": True, "sync": ctx.get_sync_info(), "state": ctx.build_full_state()})
                return

            if path == "/api/sync/run":
                mode = str(body.get("mode") or "all").lower()
                if "syncthing_dir" in body:
                    ctx.db.set_setting("syncthing_dir", str(body.get("syncthing_dir") or "").strip())
                if "cloud_sync_url" in body:
                    ctx.db.set_setting("cloud_sync_url", str(body.get("cloud_sync_url") or "").strip())
                if "cloud_sync_pin" in body:
                    ctx.db.set_setting("cloud_sync_pin", str(body.get("cloud_sync_pin") or "").strip())

                if mode == "folder":
                    res = ctx.sync_engine.sync_folder_now()
                elif mode == "cloud":
                    res = ctx.sync_engine.sync_cloud_now()
                else:
                    res = ctx.sync_engine.sync_all_now()
                self._send_json({
                    "result": res,
                    "sync": ctx.get_sync_info(),
                    "state": ctx.build_full_state(),
                })
                return

            if path == "/api/sync/browse-folder":
                try:
                    import tkinter as tk
                    from tkinter import filedialog
                    root = tk.Tk()
                    root.withdraw()
                    root.attributes("-topmost", True)
                    chosen = filedialog.askdirectory(title="Chọn thư mục Syncthing / Google Drive chung")
                    root.destroy()
                    if chosen:
                        ctx.db.set_setting("syncthing_dir", chosen)
                        res = ctx.sync_engine.sync_folder_now(chosen)
                        self._send_json({
                            "ok": True,
                            "folder": chosen,
                            "result": res,
                            "sync": ctx.get_sync_info(),
                            "state": ctx.build_full_state(),
                        })
                    else:
                        self._send_json({"ok": False, "cancelled": True})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=500)
                return

            if path == "/api/window/show":
                if ctx.on_show_window:
                    threading.Thread(target=ctx.on_show_window, daemon=True).start()
                self._send_json({"ok": True})
                return

            if path == "/api/startup":
                enabled = bool(body.get("enabled", True))
                ok, msg = set_autostart(enabled)
                self._send_json(
                    {"ok": ok, "message": msg, "autostart": is_autostart_enabled()},
                    status=200 if ok else 500,
                )
                return

            if path == "/api/update/check":
                if "feed_url" in body:
                    ctx.db.set_setting("update_feed_url", str(body.get("feed_url") or "").strip())
                status = ctx.updater.check_for_updates()
                self._send_json(status)
                return

            if path == "/api/update/install":
                ok, msg = ctx.updater.start_update_install()
                self._send_json(
                    {"ok": ok, "message": msg, "update": ctx.updater.get_status()},
                    status=200 if ok else 400,
                )
                return

            if path == "/api/habits":
                name = str(body.get("name", "")).strip()
                proc = str(body.get("process_name", "")).strip()
                if not name or not proc:
                    self._send_json({"error": "Name and process_name are required"}, status=400)
                    return
                if not proc.lower().endswith(".exe") and "." not in proc:
                    proc = f"{proc}.exe"
                exe_path = str(body.get("exe_path", "")).strip()
                basic_min = int(body.get("basic_goal_min", 2) or 2)
                goal_min = int(body.get("daily_goal_min", 30) or 30)
                basic_goal_sec = max(30, basic_min * 60)
                daily_goal_sec = max(basic_goal_sec, goal_min * 60)
                color = str(body.get("color", "#10F5A0")).strip() or "#10F5A0"
                icon = str(body.get("icon", "⚡")).strip() or "⚡"
                start_date = str(body.get("start_date", "")).strip() or None
                track_mode = str(body.get("track_mode", "open")).strip() or "open"
                habit = ctx.db.create_habit(
                    name=name,
                    process_name=proc,
                    exe_path=exe_path,
                    basic_goal_sec=basic_goal_sec,
                    daily_goal_sec=daily_goal_sec,
                    color=color,
                    icon=icon,
                    start_date=start_date,
                    track_mode=track_mode,
                )
                self._send_json({"habit": habit, "state": ctx.build_full_state()}, status=201)
                return

            if path.startswith("/api/habits/") and path.endswith("/launch"):
                parts = path.strip("/").split("/")
                if len(parts) == 4 and parts[2].isdigit():
                    habit = ctx.db.get_habit_by_id(int(parts[2]))
                    if not habit:
                        self._send_json({"error": "Habit not found"}, status=404)
                        return
                    if habit.get("device_id") and habit["device_id"] != ctx.db.local_device_id:
                        self._send_json({"ok": False, "message": "Habit này thuộc thiết bị khác (không thể launch từ PC)."}, status=400)
                        return
                    ok, msg = launch_app(habit["exe_path"], habit["process_name"])
                    self._send_json({"ok": ok, "message": msg}, status=200 if ok else 400)
                    return

            if path == "/api/settings":
                if "idle_threshold_sec" in body:
                    val = max(15, min(3600, int(body["idle_threshold_sec"])))
                    ctx.db.set_setting("idle_threshold_sec", str(val))
                if "sound_enabled" in body:
                    ctx.db.set_setting("sound_enabled", "1" if body["sound_enabled"] else "0")
                if "update_feed_url" in body:
                    ctx.db.set_setting("update_feed_url", str(body["update_feed_url"] or "").strip())
                if "auto_check_updates" in body:
                    ctx.db.set_setting("auto_check_updates", "1" if body["auto_check_updates"] else "0")
                if "sync_pin" in body:
                    ctx.db.set_setting("sync_pin", str(body["sync_pin"] or "").strip())
                self._send_json({"settings": ctx.db.get_all_settings(), "system": ctx.get_system_info()})
                return

            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

        def do_PUT(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            body = self._read_json_body()

            if path.startswith("/api/habits/"):
                parts = path.strip("/").split("/")
                if len(parts) == 3 and parts[2].isdigit():
                    hid = int(parts[2])
                    fields: Dict[str, Any] = {}
                    for k in ("name", "process_name", "exe_path", "color", "icon", "start_date", "track_mode"):
                        if k in body and body[k] is not None:
                            fields[k] = str(body[k]).strip()
                    if "basic_goal_min" in body:
                        fields["basic_goal_sec"] = max(30, int(body["basic_goal_min"]) * 60)
                    if "daily_goal_min" in body:
                        fields["daily_goal_sec"] = max(60, int(body["daily_goal_min"]) * 60)
                    updated = ctx.db.update_habit(hid, fields)
                    if not updated:
                        self._send_json({"error": "Habit not found"}, status=404)
                        return
                    self._send_json({"habit": updated, "state": ctx.build_full_state()})
                    return

            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path.startswith("/api/habits/"):
                parts = path.strip("/").split("/")
                if len(parts) == 3 and parts[2].isdigit():
                    ctx.db.delete_habit(int(parts[2]))
                    self._send_json({"ok": True, "state": ctx.build_full_state()})
                    return

            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    return HabitPulseHandler


def start_embedded_server(
    on_show_window: Optional[Callable[[], None]] = None,
    on_quit_app: Optional[Callable[[], None]] = None,
) -> tuple[AppContext, ThreadingHTTPServer, threading.Thread]:
    ctx = AppContext(on_show_window=on_show_window, on_quit_app=on_quit_app)
    ctx.start()
    server = ThreadingHTTPServer((SERVER_HOST, SERVER_PORT), make_handler(ctx))
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="HabitPulseHTTP", daemon=True)
    thread.start()
    return ctx, server, thread


def main() -> None:
    ctx, server, _ = start_embedded_server()

    def _shutdown(*_args: Any) -> None:
        print("\nShutting down Habit Pulse...")
        ctx.stop()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    print(f"Habit Pulse v{APP_VERSION} running on {SERVER_HOST}:{SERVER_PORT}")
    try:
        while True:
            signal.pause() if hasattr(signal, "pause") else threading.Event().wait(1.0)
    except KeyboardInterrupt:
        _shutdown()
    finally:
        ctx.stop()
        server.server_close()


if __name__ == "__main__":
    main()
