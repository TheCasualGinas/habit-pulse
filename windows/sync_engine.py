import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app_config import APP_NAME, APP_VERSION


def _safe_filename(device_id: str) -> str:
    clean = "".join(c for c in device_id if c.isalnum() or c in ("-", "_"))[:64]
    return clean or "device"


class CrossNetworkSyncEngine:
    """
    Handles cross-network synchronization for Windows:
      1. Syncthing / Cloud-Drive Folder Sync (conflict-free per-device JSON files under <dir>/devices/)
      2. Cloud Sync Relay Server (HTTP POST /api/sync/push with X-Sync-Pin)
    """

    def __init__(
        self,
        db: Any,
        tracker: Any,
        on_synced: Optional[Callable[[], None]] = None,
    ) -> None:
        self.db = db
        self.tracker = tracker
        self.on_synced = on_synced
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._status: Dict[str, Any] = {
            "folder_last_sync_ts": 0.0,
            "folder_status": "idle",  # idle | ok | error
            "folder_message": "",
            "folder_remote_count": 0,
            "cloud_last_sync_ts": 0.0,
            "cloud_status": "idle",
            "cloud_message": "",
            "cloud_remote_count": 0,
        }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._status)

    def _update_status(self, **kwargs: Any) -> None:
        with self._lock:
            self._status.update(kwargs)

    def build_local_snapshot(self) -> Dict[str, Any]:
        today_str = date.today().strftime("%Y-%m-%d")
        cutoff_str = (date.today() - timedelta(days=7)).strftime("%Y-%m-%d")
        live = self.tracker.get_live_state()
        running_timers = self.tracker.get_running_habit_timers()
        local_id = self.db.local_device_id

        # Fetch local sessions for last 7 days
        with self.db._lock:
            rows = self.db.conn.execute(
                """
                SELECT sync_uid, process_name, exe_path, window_title,
                       start_ts, end_ts, duration_sec, date_str, end_reason
                FROM sessions
                WHERE device_id = ? AND date_str >= ? AND (duration_sec >= 1 OR end_reason = 'active')
                ORDER BY start_ts DESC
                LIMIT 400
                """,
                (local_id, cutoff_str),
            ).fetchall()
            local_sessions = [dict(r) for r in rows]

        local_habits = self.db.get_habits_with_progress(
            running_habit_timers=running_timers,
            device_id=local_id,
        )
        local_usage = self.db.get_app_usage_summary(today_str, device_id=local_id)
        local_habit_sessions = self.db.get_habit_sessions(
            date_str=today_str, device_id=local_id, limit=120
        )
        today_total = sum(float(u.get("total_sec") or 0.0) for u in local_usage)

        return {
            "schema_version": 2,
            "updated_at": time.time(),
            "device": {
                "device_id": local_id,
                "device_name": self.db.local_device_name,
                "platform": "windows",
                "active_app": "" if live.get("is_idle") else (live.get("process_name") or ""),
                "active_title": "" if live.get("is_idle") else (live.get("window_title") or ""),
                "today_total_sec": round(today_total, 1),
                "habits_count": len(local_habits),
                "last_seen": time.time(),
            },
            "habits": local_habits,
            "today_usage": local_usage,
            "sessions": local_sessions,
            "habit_sessions": local_habit_sessions,
            "habits_full_sync": True,
        }

    def sync_folder_now(self, folder_override: Optional[str] = None) -> Dict[str, Any]:
        folder_str = (
            folder_override
            if folder_override is not None
            else self.db.get_setting("syncthing_dir", "")
        ).strip()
        if not folder_str:
            self._update_status(folder_status="idle", folder_message="Chưa chọn thư mục Syncthing.")
            return {"ok": False, "message": "Chưa cấu hình thư mục Syncthing."}

        try:
            root = Path(folder_str)
            devices_dir = root / "devices"
            devices_dir.mkdir(parents=True, exist_ok=True)

            # 1. Atomically write THIS device's own JSON file (conflict-free)
            snap = self.build_local_snapshot()
            my_file = devices_dir / f"{_safe_filename(self.db.local_device_id)}.json"
            tmp_file = devices_dir / f".{_safe_filename(self.db.local_device_id)}.json.tmp"
            tmp_file.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp_file, my_file)

            # 2. Read all OTHER devices' JSON files synced by Syncthing / Drive
            remote_count = 0
            for fp in devices_dir.glob("*.json"):
                if fp.name.startswith(".") or "sync-conflict" in fp.name.lower():
                    continue
                if fp.resolve() == my_file.resolve():
                    continue
                try:
                    data = json.loads(fp.read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        continue
                    dev = data.get("device") or {}
                    dev_id = str(dev.get("device_id") or "").strip()
                    if not dev_id or dev_id == self.db.local_device_id:
                        continue
                    self.db.ingest_remote_sync(data)
                    remote_count += 1
                except Exception:
                    continue

            msg = f"Đã đồng bộ thư mục Syncthing ({remote_count} thiết bị khác)"
            self._update_status(
                folder_last_sync_ts=time.time(),
                folder_status="ok",
                folder_message=msg,
                folder_remote_count=remote_count,
            )
            if self.on_synced:
                self.on_synced()
            return {"ok": True, "message": msg, "remote_count": remote_count}
        except Exception as exc:
            msg = f"Lỗi Syncthing folder: {exc}"
            self._update_status(folder_status="error", folder_message=msg)
            return {"ok": False, "message": msg}

    def sync_cloud_now(
        self,
        url_override: Optional[str] = None,
        pin_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        raw_url = (
            url_override
            if url_override is not None
            else self.db.get_setting("cloud_sync_url", "")
        ).strip().rstrip("/")
        pin = (
            pin_override
            if pin_override is not None
            else self.db.get_setting("cloud_sync_pin", "")
        ).strip()

        if not raw_url:
            self._update_status(cloud_status="idle", cloud_message="Chưa nhập Cloud Sync Server URL.")
            return {"ok": False, "message": "Chưa cấu hình Cloud Sync Server URL."}

        endpoint = raw_url if raw_url.endswith("/api/sync/push") else f"{raw_url}/api/sync/push"
        if not endpoint.startswith(("http://", "https://")):
            endpoint = f"https://{endpoint}"

        try:
            snap = self.build_local_snapshot()
            headers = {
                "Content-Type": "application/json; charset=utf-8",
                "User-Agent": f"{APP_NAME}/{APP_VERSION}",
            }
            if pin:
                headers["X-Sync-Pin"] = pin

            req = urllib.request.Request(
                endpoint,
                data=json.dumps(snap, ensure_ascii=False).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                body = json.loads(resp.read().decode("utf-8"))

            pull = body.get("pull") or {}
            snapshots: List[Dict[str, Any]] = pull.get("snapshots") or []
            remote_count = 0
            for rem in snapshots:
                dev = rem.get("device") or {}
                dev_id = str(dev.get("device_id") or "").strip()
                if not dev_id or dev_id == self.db.local_device_id:
                    continue
                self.db.ingest_remote_sync(rem)
                remote_count += 1

            msg = f"Đã đồng bộ Cloud Server ({remote_count} thiết bị khác)"
            self._update_status(
                cloud_last_sync_ts=time.time(),
                cloud_status="ok",
                cloud_message=msg,
                cloud_remote_count=remote_count,
            )
            if self.on_synced:
                self.on_synced()
            return {"ok": True, "message": msg, "remote_count": remote_count}
        except urllib.error.HTTPError as exc:
            detail = f"HTTP {exc.code}"
            try:
                err_j = json.loads(exc.read().decode("utf-8"))
                detail = err_j.get("error") or detail
            except Exception:
                pass
            msg = f"Cloud Sync thất bại: {detail}"
            self._update_status(cloud_status="error", cloud_message=msg)
            return {"ok": False, "message": msg}
        except Exception as exc:
            msg = f"Không kết nối được Cloud Server: {exc}"
            self._update_status(cloud_status="error", cloud_message=msg)
            return {"ok": False, "message": msg}

    def sync_all_now(self) -> Dict[str, Any]:
        results: Dict[str, Any] = {}
        if self.db.get_setting("syncthing_dir", "").strip():
            results["folder"] = self.sync_folder_now()
        if self.db.get_setting("cloud_sync_url", "").strip():
            results["cloud"] = self.sync_cloud_now()
        return {"results": results, "status": self.get_status()}

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="HabitPulseCrossSync", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        tick = 0
        # Brief initial delay so tracker has first tick ready
        self._stop.wait(4.0)
        while not self._stop.is_set():
            try:
                if self.db.get_setting("syncthing_dir", "").strip():
                    self.sync_folder_now()
                if tick % 2 == 0 and self.db.get_setting("cloud_sync_url", "").strip():
                    self.sync_cloud_now()
            except Exception:
                pass
            tick += 1
            self._stop.wait(25.0)
