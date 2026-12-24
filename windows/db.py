import sqlite3
import threading
import time
import uuid
from datetime import datetime, date, timedelta
from typing import Any, Dict, List, Optional

from app_config import (
    DEFAULT_UPDATE_URL,
    generate_sync_pin,
    get_db_path,
    get_device_name,
    get_or_create_device_id,
)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


class Database:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.local_device_id = get_or_create_device_id()
        self.local_device_name = get_device_name()
        self.conn = get_conn()
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self.conn.cursor()
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS devices (
                    device_id TEXT PRIMARY KEY,
                    device_name TEXT NOT NULL,
                    platform TEXT NOT NULL DEFAULT 'windows',
                    last_seen REAL NOT NULL,
                    active_app TEXT DEFAULT '',
                    active_title TEXT DEFAULT '',
                    is_local INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL DEFAULT '',
                    sync_uid TEXT DEFAULT '',
                    process_name TEXT NOT NULL,
                    exe_path TEXT DEFAULT '',
                    window_title TEXT DEFAULT '',
                    start_ts REAL NOT NULL,
                    end_ts REAL NOT NULL,
                    duration_sec REAL NOT NULL,
                    date_str TEXT NOT NULL,
                    end_reason TEXT DEFAULT 'active'
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_date ON sessions(date_str);
                CREATE INDEX IF NOT EXISTS idx_sessions_proc ON sessions(process_name);
                CREATE INDEX IF NOT EXISTS idx_sessions_start ON sessions(start_ts DESC);

                CREATE TABLE IF NOT EXISTS habits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL DEFAULT '',
                    platform TEXT NOT NULL DEFAULT 'windows',
                    sync_uid TEXT DEFAULT '',
                    name TEXT NOT NULL,
                    process_name TEXT NOT NULL,
                    exe_path TEXT DEFAULT '',
                    basic_goal_sec INTEGER NOT NULL DEFAULT 120,
                    daily_goal_sec INTEGER NOT NULL DEFAULT 1800,
                    color TEXT NOT NULL DEFAULT '#10F5A0',
                    icon TEXT NOT NULL DEFAULT '⚡',
                    start_date TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    track_mode TEXT NOT NULL DEFAULT 'open'
                );

                CREATE TABLE IF NOT EXISTS habit_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL DEFAULT '',
                    sync_uid TEXT DEFAULT '',
                    habit_id INTEGER NOT NULL,
                    process_name TEXT NOT NULL,
                    window_title TEXT DEFAULT '',
                    start_ts REAL NOT NULL,
                    end_ts REAL NOT NULL,
                    duration_sec REAL NOT NULL,
                    date_str TEXT NOT NULL,
                    end_reason TEXT DEFAULT 'active'
                );

                CREATE INDEX IF NOT EXISTS idx_hs_habit_date ON habit_sessions(habit_id, date_str);
                CREATE INDEX IF NOT EXISTS idx_hs_start ON habit_sessions(start_ts DESC);

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

            # Safe migrations for pre-1.1.0 databases
            def _ensure_col(table: str, col: str, ddl: str) -> None:
                cols = {r["name"] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()}
                if col not in cols:
                    cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

            _ensure_col("habits", "track_mode", "TEXT NOT NULL DEFAULT 'open'")
            _ensure_col("habits", "basic_goal_sec", "INTEGER NOT NULL DEFAULT 120")
            _ensure_col("habits", "device_id", "TEXT NOT NULL DEFAULT ''")
            _ensure_col("habits", "platform", "TEXT NOT NULL DEFAULT 'windows'")
            _ensure_col("habits", "sync_uid", "TEXT DEFAULT ''")

            _ensure_col("sessions", "device_id", "TEXT NOT NULL DEFAULT ''")
            _ensure_col("sessions", "sync_uid", "TEXT DEFAULT ''")

            _ensure_col("habit_sessions", "device_id", "TEXT NOT NULL DEFAULT ''")
            _ensure_col("habit_sessions", "sync_uid", "TEXT DEFAULT ''")

            cur.execute("CREATE INDEX IF NOT EXISTS idx_sessions_device ON sessions(device_id, date_str)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_sessions_sync_uid ON sessions(sync_uid)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_habits_device ON habits(device_id)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_habits_sync_uid ON habits(sync_uid)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_hs_sync_uid ON habit_sessions(sync_uid)")

            # Assign legacy rows to local Windows device
            cur.execute(
                "UPDATE sessions SET device_id = ? WHERE device_id = '' OR device_id IS NULL",
                (self.local_device_id,),
            )
            cur.execute(
                "UPDATE habits SET device_id = ?, platform = 'windows' WHERE device_id = '' OR device_id IS NULL",
                (self.local_device_id,),
            )
            cur.execute(
                "UPDATE habit_sessions SET device_id = ? WHERE device_id = '' OR device_id IS NULL",
                (self.local_device_id,),
            )

            # Ensure sync_uid on existing habits
            missing_uid_habits = cur.execute(
                "SELECT id FROM habits WHERE sync_uid = '' OR sync_uid IS NULL"
            ).fetchall()
            for r in missing_uid_habits:
                cur.execute(
                    "UPDATE habits SET sync_uid = ? WHERE id = ?",
                    (f"{self.local_device_id}-h-{r['id']}", r["id"]),
                )

            # Register local Windows device
            now = time.time()
            cur.execute("UPDATE devices SET is_local = 0 WHERE device_id != ?", (self.local_device_id,))
            cur.execute(
                """
                INSERT INTO devices (device_id, device_name, platform, last_seen, active_app, active_title, is_local)
                VALUES (?, ?, 'windows', ?, '', '', 1)
                ON CONFLICT(device_id) DO UPDATE SET
                    device_name = excluded.device_name,
                    platform = 'windows',
                    last_seen = excluded.last_seen,
                    is_local = 1
                """,
                (self.local_device_id, self.local_device_name, now),
            )

            # Default settings
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('idle_threshold_sec', '180')"
            )
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('sound_enabled', '1')"
            )
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('update_feed_url', ?)",
                (DEFAULT_UPDATE_URL,),
            )
            if DEFAULT_UPDATE_URL:
                cur.execute(
                    "UPDATE settings SET value = ? WHERE key = 'update_feed_url' AND (value = '' OR value IS NULL)",
                    (DEFAULT_UPDATE_URL,),
                )
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('auto_check_updates', '1')"
            )
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('sync_pin', ?)",
                (generate_sync_pin(),),
            )
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('syncthing_dir', '')"
            )
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('cloud_sync_url', '')"
            )
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('cloud_sync_pin', '')"
            )

            # One-time backfill if existing habits have prior window sessions but no habit_sessions yet
            hs_count = cur.execute("SELECT COUNT(*) AS c FROM habit_sessions").fetchone()["c"]
            if hs_count == 0:
                existing_habits = cur.execute("SELECT id, device_id, process_name FROM habits").fetchall()
                for eh in existing_habits:
                    cur.execute(
                        """
                        INSERT INTO habit_sessions (
                            device_id, habit_id, process_name, window_title,
                            start_ts, end_ts, duration_sec, date_str, end_reason
                        )
                        SELECT device_id, ?, process_name, window_title,
                               start_ts, end_ts, duration_sec, date_str,
                               CASE WHEN end_reason = 'active' THEN 'shutdown' ELSE end_reason END
                        FROM sessions
                        WHERE device_id = ? AND LOWER(process_name) = LOWER(?) AND duration_sec >= 1
                        """,
                        (eh["id"], eh["device_id"], eh["process_name"]),
                    )
            self.conn.commit()

    # ---------- Devices ----------
    def update_local_device_heartbeat(self, active_app: str = "", active_title: str = "") -> None:
        with self._lock:
            self.conn.execute(
                """
                UPDATE devices
                SET last_seen = ?, active_app = ?, active_title = ?
                WHERE device_id = ?
                """,
                (time.time(), active_app, active_title, self.local_device_id),
            )
            self.conn.commit()

    def list_devices(self, date_str: Optional[str] = None) -> List[Dict[str, Any]]:
        target_date = date_str or date.today().strftime("%Y-%m-%d")
        now = time.time()
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM devices ORDER BY is_local DESC, last_seen DESC"
            ).fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                did = r["device_id"]
                s_row = self.conn.execute(
                    "SELECT SUM(duration_sec) AS total_sec FROM sessions WHERE device_id = ? AND date_str = ?",
                    (did, target_date),
                ).fetchone()
                h_row = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM habits WHERE device_id = ?",
                    (did,),
                ).fetchone()
                is_local = bool(r["is_local"])
                last_seen = float(r["last_seen"] or 0.0)
                is_online = is_local or (now - last_seen < 180)
                out.append(
                    {
                        "device_id": did,
                        "device_name": r["device_name"],
                        "platform": r["platform"],
                        "last_seen": last_seen,
                        "active_app": r["active_app"] or "",
                        "active_title": r["active_title"] or "",
                        "is_local": is_local,
                        "is_online": is_online,
                        "today_total_sec": round(float(s_row["total_sec"] or 0.0), 1),
                        "habits_count": int(h_row["c"] or 0),
                    }
                )
            return out

    def get_device_map(self) -> Dict[str, Dict[str, Any]]:
        return {d["device_id"]: d for d in self.list_devices()}

    # ---------- Settings ----------
    def get_setting(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self.conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            self.conn.commit()

    def get_all_settings(self) -> Dict[str, Any]:
        with self._lock:
            rows = self.conn.execute("SELECT key, value FROM settings").fetchall()
            data = {r["key"]: r["value"] for r in rows}
            return {
                "idle_threshold_sec": int(data.get("idle_threshold_sec", "180")),
                "sound_enabled": data.get("sound_enabled", "1") == "1",
                "update_feed_url": data.get("update_feed_url", DEFAULT_UPDATE_URL),
                "auto_check_updates": data.get("auto_check_updates", "1") == "1",
                "sync_pin": data.get("sync_pin", ""),
                "syncthing_dir": data.get("syncthing_dir", ""),
                "cloud_sync_url": data.get("cloud_sync_url", ""),
                "cloud_sync_pin": data.get("cloud_sync_pin", ""),
            }

    # ---------- Window Sessions (General PC Usage) ----------
    def create_session(
        self,
        process_name: str,
        exe_path: str,
        window_title: str,
        start_ts: float,
    ) -> int:
        date_str = datetime.fromtimestamp(start_ts).strftime("%Y-%m-%d")
        uid = f"{self.local_device_id}-s-{int(start_ts * 1000)}-{uuid.uuid4().hex[:6]}"
        with self._lock:
            cur = self.conn.execute(
                """
                INSERT INTO sessions (
                    device_id, sync_uid, process_name, exe_path, window_title,
                    start_ts, end_ts, duration_sec, date_str, end_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
                """,
                (
                    self.local_device_id,
                    uid,
                    process_name,
                    exe_path,
                    window_title,
                    start_ts,
                    start_ts,
                    0.0,
                    date_str,
                ),
            )
            self.conn.commit()
            return int(cur.lastrowid)

    def update_session(
        self,
        session_id: int,
        end_ts: float,
        window_title: Optional[str] = None,
        end_reason: Optional[str] = None,
    ) -> None:
        with self._lock:
            row = self.conn.execute(
                "SELECT start_ts, window_title, end_reason FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if not row:
                return
            start_ts = row["start_ts"]
            safe_end = max(end_ts, start_ts)
            duration = safe_end - start_ts
            new_title = window_title if window_title is not None else row["window_title"]
            new_reason = end_reason if end_reason is not None else row["end_reason"]
            self.conn.execute(
                """
                UPDATE sessions
                SET end_ts = ?, duration_sec = ?, window_title = ?, end_reason = ?
                WHERE id = ?
                """,
                (safe_end, duration, new_title, new_reason, session_id),
            )
            self.conn.commit()

    def close_orphan_sessions(self) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE sessions SET end_reason = 'shutdown' WHERE device_id = ? AND end_reason = 'active'",
                (self.local_device_id,),
            )
            self.conn.execute(
                "UPDATE habit_sessions SET end_reason = 'shutdown' WHERE device_id = ? AND end_reason = 'active'",
                (self.local_device_id,),
            )
            self.conn.commit()

    # ---------- Dedicated Habit Sessions ----------
    def create_habit_session(
        self,
        habit_id: int,
        process_name: str,
        window_title: str,
        start_ts: float,
    ) -> int:
        date_str = datetime.fromtimestamp(start_ts).strftime("%Y-%m-%d")
        uid = f"{self.local_device_id}-hs-{habit_id}-{int(start_ts * 1000)}"
        with self._lock:
            cur = self.conn.execute(
                """
                INSERT INTO habit_sessions (
                    device_id, sync_uid, habit_id, process_name, window_title,
                    start_ts, end_ts, duration_sec, date_str, end_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
                """,
                (
                    self.local_device_id,
                    uid,
                    habit_id,
                    process_name,
                    window_title,
                    start_ts,
                    start_ts,
                    0.0,
                    date_str,
                ),
            )
            self.conn.commit()
            return int(cur.lastrowid)

    def update_habit_session(
        self,
        session_id: int,
        end_ts: float,
        window_title: Optional[str] = None,
        end_reason: Optional[str] = None,
    ) -> None:
        with self._lock:
            row = self.conn.execute(
                "SELECT start_ts, window_title, end_reason FROM habit_sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if not row:
                return
            start_ts = row["start_ts"]
            safe_end = max(end_ts, start_ts)
            duration = safe_end - start_ts
            new_title = window_title if window_title is not None else row["window_title"]
            new_reason = end_reason if end_reason is not None else row["end_reason"]
            self.conn.execute(
                """
                UPDATE habit_sessions
                SET end_ts = ?, duration_sec = ?, window_title = ?, end_reason = ?
                WHERE id = ?
                """,
                (safe_end, duration, new_title, new_reason, session_id),
            )
            self.conn.commit()

    def _normalize_device_filter(self, device_id: Optional[str]) -> Optional[str]:
        if not device_id or device_id.lower() == "all":
            return None
        if device_id.lower() == "local":
            return self.local_device_id
        return device_id

    def get_habit_sessions(
        self,
        date_str: Optional[str] = None,
        process_name: Optional[str] = None,
        device_id: Optional[str] = None,
        limit: int = 120,
    ) -> List[Dict[str, Any]]:
        dev_filter = self._normalize_device_filter(device_id)
        with self._lock:
            clauses = ["hs.duration_sec >= 1 OR hs.end_reason = 'active'"]
            params: List[Any] = []
            if date_str:
                clauses.append("hs.date_str = ?")
                params.append(date_str)
            if process_name:
                clauses.append("LOWER(hs.process_name) = LOWER(?)")
                params.append(process_name)
            if dev_filter:
                clauses.append("hs.device_id = ?")
                params.append(dev_filter)
            where_sql = " AND ".join(f"({c})" for c in clauses)
            params.append(limit)
            rows = self.conn.execute(
                f"""
                SELECT hs.id, hs.device_id, hs.habit_id, hs.process_name, hs.window_title,
                       hs.start_ts, hs.end_ts, hs.duration_sec, hs.date_str, hs.end_reason,
                       COALESCE(h.name, hs.process_name) AS habit_name,
                       COALESCE(h.icon, '⚡') AS habit_icon,
                       COALESCE(h.color, '#10F5A0') AS habit_color,
                       COALESCE(d.device_name, hs.device_id) AS device_name,
                       COALESCE(d.platform, 'windows') AS platform
                FROM habit_sessions hs
                LEFT JOIN habits h ON h.id = hs.habit_id
                LEFT JOIN devices d ON d.device_id = hs.device_id
                WHERE {where_sql}
                ORDER BY hs.start_ts DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_sessions(
        self,
        date_str: Optional[str] = None,
        process_name: Optional[str] = None,
        device_id: Optional[str] = None,
        limit: int = 120,
    ) -> List[Dict[str, Any]]:
        dev_filter = self._normalize_device_filter(device_id)
        with self._lock:
            clauses = ["s.duration_sec >= 1 OR s.end_reason = 'active'"]
            params: List[Any] = []
            if date_str:
                clauses.append("s.date_str = ?")
                params.append(date_str)
            if process_name:
                clauses.append("LOWER(s.process_name) = LOWER(?)")
                params.append(process_name)
            if dev_filter:
                clauses.append("s.device_id = ?")
                params.append(dev_filter)
            where_sql = " AND ".join(f"({c})" for c in clauses)
            params.append(limit)
            rows = self.conn.execute(
                f"""
                SELECT s.id, s.device_id, s.process_name, s.exe_path, s.window_title,
                       s.start_ts, s.end_ts, s.duration_sec, s.date_str, s.end_reason,
                       COALESCE(d.device_name, s.device_id) AS device_name,
                       COALESCE(d.platform, 'windows') AS platform
                FROM sessions s
                LEFT JOIN devices d ON d.device_id = s.device_id
                WHERE {where_sql}
                ORDER BY s.start_ts DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_app_usage_summary(
        self,
        date_str: Optional[str] = None,
        device_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        target_date = date_str or date.today().strftime("%Y-%m-%d")
        dev_filter = self._normalize_device_filter(device_id)
        with self._lock:
            params: List[Any] = [target_date]
            dev_clause = ""
            if dev_filter:
                dev_clause = "AND s.device_id = ?"
                params.append(dev_filter)
            rows = self.conn.execute(
                f"""
                SELECT
                    s.device_id,
                    COALESCE(d.device_name, s.device_id) AS device_name,
                    COALESCE(d.platform, 'windows') AS platform,
                    s.process_name,
                    MAX(s.exe_path) AS exe_path,
                    MAX(s.window_title) AS sample_title,
                    SUM(s.duration_sec) AS total_sec,
                    COUNT(*) AS session_count,
                    MAX(s.end_ts) AS last_seen
                FROM sessions s
                LEFT JOIN devices d ON d.device_id = s.device_id
                WHERE s.date_str = ? {dev_clause}
                  AND (s.duration_sec >= 1 OR s.end_reason = 'active')
                GROUP BY s.device_id, LOWER(s.process_name)
                ORDER BY total_sec DESC
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_known_apps(self, device_id: Optional[str] = None) -> List[Dict[str, Any]]:
        dev_filter = self._normalize_device_filter(device_id) or self.local_device_id
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT
                    process_name,
                    MAX(exe_path) AS exe_path,
                    SUM(duration_sec) AS total_sec,
                    MAX(end_ts) AS last_seen
                FROM sessions
                WHERE device_id = ?
                GROUP BY LOWER(process_name)
                ORDER BY last_seen DESC
                LIMIT 60
                """,
                (dev_filter,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---------- Habits ----------
    def list_raw_habits(self, local_only: bool = False) -> List[Dict[str, Any]]:
        with self._lock:
            if local_only:
                rows = self.conn.execute(
                    "SELECT * FROM habits WHERE device_id = ? ORDER BY created_at ASC",
                    (self.local_device_id,),
                ).fetchall()
            else:
                rows = self.conn.execute("SELECT * FROM habits ORDER BY created_at ASC").fetchall()
            return [dict(r) for r in rows]

    def create_habit(
        self,
        name: str,
        process_name: str,
        exe_path: str,
        daily_goal_sec: int,
        basic_goal_sec: int = 120,
        color: str = "#10F5A0",
        icon: str = "⚡",
        start_date: Optional[str] = None,
        track_mode: str = "open",
        device_id: Optional[str] = None,
        platform: str = "windows",
        sync_uid: Optional[str] = None,
    ) -> Dict[str, Any]:
        today_str = start_date or date.today().strftime("%Y-%m-%d")
        now_ts = time.time()
        safe_mode = "focus" if track_mode == "focus" else "open"
        safe_basic = max(30, int(basic_goal_sec))
        safe_full = max(safe_basic, int(daily_goal_sec))
        target_dev = device_id or self.local_device_id
        uid = sync_uid or f"{target_dev}-h-{uuid.uuid4().hex[:10]}"
        with self._lock:
            cur = self.conn.execute(
                """
                INSERT INTO habits (
                    device_id, platform, sync_uid,
                    name, process_name, exe_path, basic_goal_sec, daily_goal_sec,
                    color, icon, start_date, created_at, track_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_dev,
                    platform,
                    uid,
                    name,
                    process_name,
                    exe_path,
                    safe_basic,
                    safe_full,
                    color,
                    icon,
                    today_str,
                    now_ts,
                    safe_mode,
                ),
            )
            self.conn.commit()
            habit_id = int(cur.lastrowid)
            # Import any sessions already logged today on this device for this app
            cur.execute(
                """
                INSERT INTO habit_sessions (
                    device_id, habit_id, process_name, window_title,
                    start_ts, end_ts, duration_sec, date_str, end_reason
                )
                SELECT device_id, ?, process_name, window_title,
                       start_ts, end_ts, duration_sec, date_str,
                       CASE WHEN end_reason = 'active' THEN 'switched' ELSE end_reason END
                FROM sessions
                WHERE device_id = ? AND LOWER(process_name) = LOWER(?) AND date_str = ? AND duration_sec >= 1
                """,
                (habit_id, target_dev, process_name, date.today().strftime("%Y-%m-%d")),
            )
            self.conn.commit()
        return self.get_habit_by_id(habit_id)

    def update_habit(self, habit_id: int, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        allowed = {
            "name",
            "process_name",
            "exe_path",
            "basic_goal_sec",
            "daily_goal_sec",
            "color",
            "icon",
            "start_date",
            "track_mode",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if "track_mode" in updates:
            updates["track_mode"] = "focus" if updates["track_mode"] == "focus" else "open"
        if not updates:
            return self.get_habit_by_id(habit_id)
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [habit_id]
        with self._lock:
            self.conn.execute(f"UPDATE habits SET {set_clause} WHERE id = ?", params)
            self.conn.commit()
        return self.get_habit_by_id(habit_id)

    def delete_habit(self, habit_id: int) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM habits WHERE id = ?", (habit_id,))
            self.conn.execute("DELETE FROM habit_sessions WHERE habit_id = ?", (habit_id,))
            self.conn.commit()

    def get_habit_by_id(self, habit_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self.conn.execute("SELECT * FROM habits WHERE id = ?", (habit_id,)).fetchone()
            return dict(row) if row else None

    def get_habits_with_progress(
        self,
        running_habit_timers: Optional[Dict[int, Dict[str, Any]]] = None,
        device_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        today = date.today()
        today_str = today.strftime("%Y-%m-%d")
        running_map = running_habit_timers or {}
        dev_filter = self._normalize_device_filter(device_id)
        dev_map = self.get_device_map()

        with self._lock:
            if dev_filter:
                habits = [
                    dict(r)
                    for r in self.conn.execute(
                        "SELECT * FROM habits WHERE device_id = ? ORDER BY created_at ASC",
                        (dev_filter,),
                    ).fetchall()
                ]
            else:
                habits = [
                    dict(r)
                    for r in self.conn.execute("SELECT * FROM habits ORDER BY created_at ASC").fetchall()
                ]
            if not habits:
                return []

            results = []
            for h in habits:
                hid = h["id"]
                h_dev_id = h.get("device_id") or self.local_device_id
                dev_info = dev_map.get(h_dev_id, {})
                basic_goal = max(30, int(h.get("basic_goal_sec") or 120))
                full_goal = max(basic_goal, int(h.get("daily_goal_sec") or 1800))

                try:
                    start_dt = datetime.strptime(h["start_date"], "%Y-%m-%d").date()
                except ValueError:
                    start_dt = today

                cycle_day_today = max(1, (today - start_dt).days + 1)
                in_phase_1 = cycle_day_today <= 14
                today_required_goal = basic_goal if in_phase_1 else full_goal

                end_dt = start_dt + timedelta(days=29)
                start_s = start_dt.strftime("%Y-%m-%d")
                end_s = end_dt.strftime("%Y-%m-%d")

                hs_rows = self.conn.execute(
                    """
                    SELECT date_str, SUM(duration_sec) AS total_sec
                    FROM habit_sessions
                    WHERE habit_id = ? AND date_str >= ? AND date_str <= ?
                    GROUP BY date_str
                    """,
                    (hid, start_s, end_s),
                ).fetchall()
                daily_map = {r["date_str"]: float(r["total_sec"] or 0.0) for r in hs_rows}

                # For remote devices (e.g. Android), if sessions exist directly for that package, take max per day
                if h_dev_id != self.local_device_id:
                    rem_rows = self.conn.execute(
                        """
                        SELECT date_str, SUM(duration_sec) AS total_sec
                        FROM sessions
                        WHERE device_id = ? AND LOWER(process_name) = LOWER(?)
                          AND date_str >= ? AND date_str <= ?
                        GROUP BY date_str
                        """,
                        (h_dev_id, h["process_name"], start_s, end_s),
                    ).fetchall()
                    for rr in rem_rows:
                        d_s = rr["date_str"]
                        daily_map[d_s] = max(daily_map.get(d_s, 0.0), float(rr["total_sec"] or 0.0))

                if today_str not in daily_map:
                    hs_today = self.conn.execute(
                        "SELECT SUM(duration_sec) AS s FROM habit_sessions WHERE habit_id = ? AND date_str = ?",
                        (hid, today_str),
                    ).fetchone()
                    today_sec = float(hs_today["s"] or 0.0) if hs_today else 0.0
                else:
                    today_sec = daily_map[today_str]

                hs_all = self.conn.execute(
                    "SELECT SUM(duration_sec) AS s FROM habit_sessions WHERE habit_id = ?",
                    (hid,),
                ).fetchone()
                total_sec_all = float(hs_all["s"] or 0.0) if hs_all else 0.0
                if h_dev_id != self.local_device_id:
                    s_all = self.conn.execute(
                        "SELECT SUM(duration_sec) AS s FROM sessions WHERE device_id = ? AND LOWER(process_name) = LOWER(?)",
                        (h_dev_id, h["process_name"]),
                    ).fetchone()
                    total_sec_all = max(total_sec_all, float(s_all["s"] or 0.0) if s_all else 0.0)

                days: List[Dict[str, Any]] = []
                completed_days = 0
                maxed_days = 0
                for idx in range(30):
                    day_num = idx + 1
                    d = start_dt + timedelta(days=idx)
                    d_str = d.strftime("%Y-%m-%d")
                    sec = daily_map.get(d_str, 0.0)
                    day_goal = basic_goal if day_num <= 14 else full_goal
                    pct = min(100.0, (sec / day_goal) * 100.0)
                    completed = sec >= day_goal
                    full_completed = sec >= full_goal
                    if completed:
                        completed_days += 1
                    if full_completed:
                        maxed_days += 1
                    days.append(
                        {
                            "day_num": day_num,
                            "date_str": d_str,
                            "seconds": round(sec, 1),
                            "goal_sec": day_goal,
                            "pct": round(pct, 1),
                            "completed": completed,
                            "full_completed": full_completed,
                            "phase": 1 if day_num <= 14 else 2,
                            "is_today": d == today,
                            "is_future": d > today,
                            "is_milestone_14": day_num == 14,
                        }
                    )

                def _day_goal_for(dt: date) -> int:
                    day_index = (dt - start_dt).days + 1
                    return basic_goal if day_index <= 14 else full_goal

                streak = 0
                check_dt = today
                if daily_map.get(today_str, today_sec) < _day_goal_for(today):
                    check_dt = today - timedelta(days=1)
                while check_dt >= start_dt:
                    c_str = check_dt.strftime("%Y-%m-%d")
                    if daily_map.get(c_str, 0.0) >= _day_goal_for(check_dt):
                        streak += 1
                        check_dt -= timedelta(days=1)
                    else:
                        break

                day14_info = days[13]
                habit_formed = completed_days >= 14 or day14_info["completed"]
                xp = int(total_sec_all // 6) + completed_days * 150 + maxed_days * 100
                level = max(1, (xp // 500) + 1)
                level_xp = xp % 500

                live_info = running_map.get(hid)
                is_running = live_info is not None
                live_session_sec = float(live_info["elapsed_sec"]) if live_info else 0.0

                today_basic_done = today_sec >= basic_goal
                today_full_done = today_sec >= full_goal
                today_completed = today_sec >= today_required_goal
                today_basic_pct = round(min(100.0, (today_sec / basic_goal) * 100.0), 2)
                today_full_pct = round(min(100.0, (today_sec / full_goal) * 100.0), 2)

                in_bonus_stage = in_phase_1 and today_basic_done and full_goal > basic_goal
                active_bar_pct = today_full_pct if (in_bonus_stage or not in_phase_1) else today_basic_pct

                results.append(
                    {
                        **h,
                        "device_id": h_dev_id,
                        "device_name": dev_info.get("device_name", h_dev_id),
                        "platform": h.get("platform") or dev_info.get("platform", "windows"),
                        "is_local_device": h_dev_id == self.local_device_id,
                        "basic_goal_sec": basic_goal,
                        "daily_goal_sec": full_goal,
                        "cycle_day_today": cycle_day_today,
                        "in_phase_1": in_phase_1,
                        "today_required_goal_sec": today_required_goal,
                        "today_sec": round(today_sec, 1),
                        "today_pct": active_bar_pct,
                        "today_basic_pct": today_basic_pct,
                        "today_full_pct": today_full_pct,
                        "today_basic_done": today_basic_done,
                        "today_full_done": today_full_done,
                        "today_completed": today_completed,
                        "in_bonus_stage": in_bonus_stage,
                        "completed_days": completed_days,
                        "maxed_days": maxed_days,
                        "streak": streak,
                        "habit_formed": habit_formed,
                        "day14_completed": day14_info["completed"],
                        "xp": xp,
                        "level": level,
                        "level_xp": level_xp,
                        "level_xp_max": 500,
                        "is_running": is_running,
                        "live_session_sec": round(live_session_sec, 1),
                        "days": days,
                    }
                )

            return results

    def get_player_stats(
        self,
        running_habit_timers: Optional[Dict[int, Dict[str, Any]]] = None,
        device_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        today_str = date.today().strftime("%Y-%m-%d")
        dev_filter = self._normalize_device_filter(device_id)
        with self._lock:
            if dev_filter:
                row = self.conn.execute(
                    "SELECT SUM(duration_sec) AS total_sec FROM sessions WHERE device_id = ? AND date_str = ?",
                    (dev_filter, today_str),
                ).fetchone()
                all_row = self.conn.execute(
                    "SELECT SUM(duration_sec) AS total_sec FROM sessions WHERE device_id = ?",
                    (dev_filter,),
                ).fetchone()
            else:
                row = self.conn.execute(
                    "SELECT SUM(duration_sec) AS total_sec FROM sessions WHERE date_str = ?",
                    (today_str,),
                ).fetchone()
                all_row = self.conn.execute(
                    "SELECT SUM(duration_sec) AS total_sec FROM sessions"
                ).fetchone()
            today_total_sec = float(row["total_sec"] or 0.0) if row else 0.0
            all_sec = float(all_row["total_sec"] or 0.0) if all_row else 0.0

        habits = self.get_habits_with_progress(
            running_habit_timers=running_habit_timers,
            device_id=device_id,
        )
        total_xp = sum(h["xp"] for h in habits) + int(all_sec // 30)
        level = max(1, (total_xp // 1000) + 1)
        level_xp = total_xp % 1000
        completed_today = sum(1 for h in habits if h["today_completed"])
        formed_count = sum(1 for h in habits if h["habit_formed"])

        return {
            "level": level,
            "total_xp": total_xp,
            "level_xp": level_xp,
            "level_xp_max": 1000,
            "today_total_sec": round(today_total_sec, 1),
            "habits_total": len(habits),
            "habits_completed_today": completed_today,
            "habits_formed": formed_count,
        }

    # ---------- Multi-Device Sync Engine ----------
    def ingest_remote_sync(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        dev = payload.get("device") or {}
        dev_id = str(dev.get("device_id") or "").strip()
        if not dev_id or dev_id == self.local_device_id:
            raise ValueError("Invalid remote device_id")

        dev_name = str(dev.get("device_name") or dev_id).strip()
        platform = str(dev.get("platform") or "android").strip().lower()
        active_app = str(dev.get("active_app") or "").strip()
        active_title = str(dev.get("active_title") or "").strip()
        now = time.time()
        reported_seen = float(dev.get("last_seen") or payload.get("updated_at") or now)
        effective_seen = min(now, reported_seen) if reported_seen > 0 else now

        sessions_in = payload.get("sessions") or []
        habits_in = payload.get("habits") or []

        sessions_upserted = 0
        habits_upserted = 0

        with self._lock:
            cur = self.conn.cursor()
            cur.execute(
                """
                INSERT INTO devices (device_id, device_name, platform, last_seen, active_app, active_title, is_local)
                VALUES (?, ?, ?, ?, ?, ?, 0)
                ON CONFLICT(device_id) DO UPDATE SET
                    device_name = excluded.device_name,
                    platform = excluded.platform,
                    last_seen = MAX(devices.last_seen, excluded.last_seen),
                    active_app = excluded.active_app,
                    active_title = excluded.active_title
                """,
                (dev_id, dev_name, platform, effective_seen, active_app, active_title),
            )

            # Upsert remote app sessions (idempotent by sync_uid)
            for s in sessions_in:
                proc = str(s.get("process_name") or "").strip()
                if not proc:
                    continue
                start_ts = float(s.get("start_ts") or 0.0)
                end_ts = float(s.get("end_ts") or start_ts)
                dur = max(0.0, float(s.get("duration_sec") or (end_ts - start_ts)))
                if start_ts <= 0 or dur < 1:
                    continue
                date_str = str(s.get("date_str") or datetime.fromtimestamp(start_ts).strftime("%Y-%m-%d"))
                title = str(s.get("window_title") or s.get("app_label") or proc)
                end_reason = str(s.get("end_reason") or "switched")
                uid = str(s.get("sync_uid") or f"{dev_id}-s-{int(start_ts * 1000)}-{proc}")

                existing = cur.execute(
                    "SELECT id FROM sessions WHERE sync_uid = ?", (uid,)
                ).fetchone()
                if existing:
                    cur.execute(
                        """
                        UPDATE sessions
                        SET end_ts = ?, duration_sec = ?, window_title = ?, end_reason = ?
                        WHERE id = ?
                        """,
                        (end_ts, dur, title, end_reason, existing["id"]),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO sessions (
                            device_id, sync_uid, process_name, exe_path, window_title,
                            start_ts, end_ts, duration_sec, date_str, end_reason
                        ) VALUES (?, ?, ?, '', ?, ?, ?, ?, ?, ?)
                        """,
                        (dev_id, uid, proc, title, start_ts, end_ts, dur, date_str, end_reason),
                    )
                sessions_upserted += 1

            # Upsert remote habits (sync_uid keyed) + sync habit_sessions from remote sessions
            remote_uids: List[str] = []
            for h in habits_in:
                uid = str(h.get("sync_uid") or "").strip()
                proc = str(h.get("process_name") or "").strip()
                name = str(h.get("name") or proc).strip()
                if not uid or not proc:
                    continue
                remote_uids.append(uid)
                basic_sec = max(30, int(h.get("basic_goal_sec") or 120))
                full_sec = max(basic_sec, int(h.get("daily_goal_sec") or 1800))
                color = str(h.get("color") or "#00E5FF")
                icon = str(h.get("icon") or "📱")
                start_date = str(h.get("start_date") or date.today().strftime("%Y-%m-%d"))
                created_at = float(h.get("created_at") or now)

                existing_h = cur.execute(
                    "SELECT id FROM habits WHERE sync_uid = ?", (uid,)
                ).fetchone()
                if existing_h:
                    hid = existing_h["id"]
                    cur.execute(
                        """
                        UPDATE habits
                        SET name = ?, process_name = ?, basic_goal_sec = ?, daily_goal_sec = ?,
                            color = ?, icon = ?, start_date = ?
                        WHERE id = ?
                        """,
                        (name, proc, basic_sec, full_sec, color, icon, start_date, hid),
                    )
                else:
                    c2 = cur.execute(
                        """
                        INSERT INTO habits (
                            device_id, platform, sync_uid, name, process_name, exe_path,
                            basic_goal_sec, daily_goal_sec, color, icon, start_date, created_at, track_mode
                        ) VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, 'open')
                        """,
                        (dev_id, platform, uid, name, proc, basic_sec, full_sec, color, icon, start_date, created_at),
                    )
                    hid = int(c2.lastrowid)

                # Mirror matching sessions of this remote device into habit_sessions
                cur.execute("DELETE FROM habit_sessions WHERE habit_id = ? AND device_id = ?", (hid, dev_id))
                cur.execute(
                    """
                    INSERT INTO habit_sessions (
                        device_id, sync_uid, habit_id, process_name, window_title,
                        start_ts, end_ts, duration_sec, date_str, end_reason
                    )
                    SELECT device_id, sync_uid, ?, process_name, window_title,
                           start_ts, end_ts, duration_sec, date_str, end_reason
                    FROM sessions
                    WHERE device_id = ? AND LOWER(process_name) = LOWER(?) AND duration_sec >= 1
                    """,
                    (hid, dev_id, proc),
                )
                habits_upserted += 1

            # Remove deleted remote habits if client explicitly sent full habits list
            if payload.get("habits_full_sync") is True:
                existing_remote = cur.execute(
                    "SELECT id, sync_uid FROM habits WHERE device_id = ?", (dev_id,)
                ).fetchall()
                remote_uid_set = set(remote_uids)
                for row in existing_remote:
                    if row["sync_uid"] not in remote_uid_set:
                        cur.execute("DELETE FROM habits WHERE id = ?", (row["id"],))
                        cur.execute("DELETE FROM habit_sessions WHERE habit_id = ?", (row["id"],))

            self.conn.commit()

        return {
            "ok": True,
            "device_id": dev_id,
            "sessions_upserted": sessions_upserted,
            "habits_upserted": habits_upserted,
        }

    def build_sync_pull_payload(
        self,
        running_habit_timers: Optional[Dict[int, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        today_str = date.today().strftime("%Y-%m-%d")
        return {
            "hub_device_id": self.local_device_id,
            "hub_device_name": self.local_device_name,
            "today_str": today_str,
            "server_ts": time.time(),
            "devices": self.list_devices(today_str),
            "habits": self.get_habits_with_progress(running_habit_timers=running_habit_timers, device_id="all"),
            "today_usage": self.get_app_usage_summary(today_str, device_id="all"),
            "habit_sessions": self.get_habit_sessions(date_str=today_str, device_id="all", limit=150),
            "sessions": self.get_sessions(date_str=today_str, device_id="all", limit=150),
        }
