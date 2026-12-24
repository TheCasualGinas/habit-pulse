import ctypes
import ctypes.wintypes as wintypes
import os
import subprocess
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from db import Database


# Win32 Constants
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
SW_RESTORE = 9
SW_SHOW = 5

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("dwTime", wintypes.DWORD),
    ]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


# Configure 64-bit safe signatures
kernel32.GetTickCount64.restype = ctypes.c_ulonglong
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL

user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
user32.GetLastInputInfo.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL


IGNORED_PROCESSES = {
    "lockapp.exe",
    "searchhost.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "idle",
    "",
}


def get_idle_seconds() -> float:
    """Return seconds since last keyboard or mouse input using Win32 GetLastInputInfo."""
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(lii)):
        return 0.0
    now_tick32 = kernel32.GetTickCount64() & 0xFFFFFFFF
    elapsed_ms = (now_tick32 - lii.dwTime) & 0xFFFFFFFF
    return elapsed_ms / 1000.0


def get_process_info_from_pid(pid: int) -> Tuple[str, str]:
    """Return (process_name, full_exe_path) for a PID."""
    if pid <= 0:
        return "", ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return "", ""
    try:
        buf_size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_size)):
            exe_path = buf.value
            proc_name = os.path.basename(exe_path)
            return proc_name, exe_path
        return "", ""
    finally:
        kernel32.CloseHandle(handle)


def get_running_process_names() -> Set[str]:
    """Fast Win32 process snapshot returning lowercase process names (e.g. {'fl64.exe', ...})."""
    procs: Set[str] = set()
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return procs
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                name = entry.szExeFile.strip().lower()
                if name:
                    procs.add(name)
                if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snap)
    return procs


def get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def get_active_window_info() -> Tuple[str, str, str]:
    """Return (process_name, exe_path, window_title) of the current foreground window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", "", ""
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc_name, exe_path = get_process_info_from_pid(pid.value)
    title = get_window_title(hwnd)
    return proc_name, exe_path, title


def list_running_window_apps() -> List[Dict[str, Any]]:
    """Enumerate visible top-level windows to let user pick running apps easily."""
    found: Dict[str, Dict[str, Any]] = {}

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        title = get_window_title(hwnd)
        if not title:
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name, exe_path = get_process_info_from_pid(pid.value)
        if not proc_name or proc_name.lower() in IGNORED_PROCESSES:
            return True
        key = proc_name.lower()
        if key not in found:
            found[key] = {
                "process_name": proc_name,
                "exe_path": exe_path,
                "sample_title": title,
                "hwnd": hwnd,
            }
        return True

    user32.EnumWindows(WNDENUMPROC(_callback), 0)
    return sorted(found.values(), key=lambda x: x["process_name"].lower())


def get_open_window_title_map() -> Dict[str, str]:
    """Map lowercase process_name -> visible window title."""
    mapping: Dict[str, str] = {}
    for item in list_running_window_apps():
        mapping[item["process_name"].lower()] = item["sample_title"]
    return mapping


def focus_running_window(process_name: str) -> bool:
    """If an app with process_name already has a window open, restore & bring it to foreground."""
    if not process_name:
        return False
    target = process_name.lower()
    for item in list_running_window_apps():
        if item["process_name"].lower() == target:
            hwnd = item["hwnd"]
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            else:
                user32.ShowWindow(hwnd, SW_SHOW)
            user32.SetForegroundWindow(hwnd)
            return True
    return False


def launch_app(exe_path: str, process_name: str = "") -> Tuple[bool, str]:
    """Focus already-open app window, or launch the application by exe_path / process name."""
    if process_name and focus_running_window(process_name):
        return True, f"Brought {process_name} to front"

    target = (exe_path or "").strip()
    if target and os.path.exists(target):
        try:
            os.startfile(target)  # type: ignore[attr-defined]
            return True, f"Launched {os.path.basename(target)}"
        except Exception as exc:
            try:
                subprocess.Popen([target], close_fds=True)
                return True, f"Launched {os.path.basename(target)}"
            except Exception as exc2:
                return False, f"Failed to launch: {exc2 or exc}"
    if process_name:
        try:
            subprocess.Popen(process_name, shell=True, close_fds=True)
            return True, f"Started {process_name}"
        except Exception as exc:
            return False, f"Could not launch {process_name}: {exc}"
    return False, "No executable path configured for this habit."


class ActivityTracker:
    """
    Two-layer Windows activity tracker:
    1. Foreground window tracking (`sessions` table) for overall PC app breakdown.
    2. Dedicated habit tracking (`habit_sessions` table):
       - track_mode='open': runs whenever the habit's app is running on Windows (even if open alongside Habit Pulse) and user is not Idle/Sleep.
       - track_mode='focus': runs only when the habit's app is the foreground focused window.
    - Automatically ends all sessions on PC Sleep/Hibernate, Screen Lock, or Idle/AFK.
    """

    def __init__(self, db: Database, on_tick: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
        self.db = db
        self.on_tick = on_tick
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()

        # Foreground window session state
        self.current_session_id: Optional[int] = None
        self.current_process: str = ""
        self.current_exe_path: str = ""
        self.current_title: str = ""
        self.current_start_ts: float = 0.0
        self.current_date_str: str = ""

        # Active habit sessions: habit_id -> dict(session_id, start_ts, date_str, process_name, window_title)
        self.active_habit_sessions: Dict[int, Dict[str, Any]] = {}

        self.is_idle: bool = False
        self.idle_seconds: float = 0.0
        self.last_status_note: str = "Tracking active"
        self._last_tick_ts: float = time.time()
        self._heartbeat_tick: int = 0

    def start(self) -> None:
        self.db.close_orphan_sessions()
        self._stop_event.clear()
        self._last_tick_ts = time.time()
        self._thread = threading.Thread(target=self._run_loop, name="WinActivityTracker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        now = time.time()
        with self._lock:
            self._end_current_window(now, "shutdown")
            self._end_all_habit_sessions(now, "shutdown")
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _clear_current_window(self) -> None:
        self.current_session_id = None
        self.current_process = ""
        self.current_exe_path = ""
        self.current_title = ""
        self.current_start_ts = 0.0
        self.current_date_str = ""

    def _end_current_window(self, end_ts: float, reason: str) -> None:
        if self.current_session_id is not None:
            self.db.update_session(
                self.current_session_id,
                end_ts=end_ts,
                end_reason=reason,
            )
            self._clear_current_window()

    def _start_new_window(self, proc: str, exe_path: str, title: str, now_ts: float) -> None:
        sid = self.db.create_session(proc, exe_path, title, now_ts)
        self.current_session_id = sid
        self.current_process = proc
        self.current_exe_path = exe_path
        self.current_title = title
        self.current_start_ts = now_ts
        self.current_date_str = datetime.fromtimestamp(now_ts).strftime("%Y-%m-%d")

    def _end_habit_session(self, habit_id: int, end_ts: float, reason: str) -> None:
        info = self.active_habit_sessions.pop(habit_id, None)
        if info:
            safe_end = max(info["start_ts"], end_ts)
            self.db.update_habit_session(
                info["session_id"],
                end_ts=safe_end,
                end_reason=reason,
            )

    def _end_all_habit_sessions(self, end_ts: float, reason: str) -> None:
        for hid in list(self.active_habit_sessions.keys()):
            self._end_habit_session(hid, end_ts, reason)

    def _sync_habit_sessions(
        self,
        now: float,
        today_str: str,
        fg_proc: str,
        fg_title: str,
        running_procs: Set[str],
        window_titles: Dict[str, str],
    ) -> None:
        habits = self.db.list_raw_habits(local_only=True)
        valid_ids = {h["id"] for h in habits}

        # Close sessions for deleted habits
        for hid in list(self.active_habit_sessions.keys()):
            if hid not in valid_ids:
                self._end_habit_session(hid, now, "deleted")

        fg_lower = fg_proc.lower()
        for h in habits:
            hid = h["id"]
            proc_name = h["process_name"]
            proc_lower = proc_name.lower()
            mode = h.get("track_mode", "open")

            if mode == "focus":
                should_run = fg_lower == proc_lower
                stop_reason = "switched"
            else:
                # 'open' mode: run whenever the process is open on Windows (and user is active)
                should_run = (proc_lower in running_procs) or (fg_lower == proc_lower)
                stop_reason = "app_closed"

            current_info = self.active_habit_sessions.get(hid)

            if should_run:
                title = (
                    fg_title
                    if fg_lower == proc_lower and fg_title
                    else window_titles.get(proc_lower, "")
                )
                if current_info is None:
                    sid = self.db.create_habit_session(hid, proc_name, title, now)
                    self.active_habit_sessions[hid] = {
                        "session_id": sid,
                        "start_ts": now,
                        "date_str": today_str,
                        "process_name": proc_name,
                        "window_title": title,
                    }
                elif current_info["date_str"] != today_str:
                    # Midnight rollover
                    self._end_habit_session(hid, now, "midnight")
                    sid = self.db.create_habit_session(hid, proc_name, title, now)
                    self.active_habit_sessions[hid] = {
                        "session_id": sid,
                        "start_ts": now,
                        "date_str": today_str,
                        "process_name": proc_name,
                        "window_title": title,
                    }
                else:
                    if title:
                        current_info["window_title"] = title
                    self.db.update_habit_session(
                        current_info["session_id"],
                        end_ts=now,
                        window_title=current_info["window_title"],
                    )
            else:
                if current_info is not None:
                    self._end_habit_session(hid, now, stop_reason)

    def get_running_habit_timers(self) -> Dict[int, Dict[str, Any]]:
        with self._lock:
            now = time.time()
            out: Dict[int, Dict[str, Any]] = {}
            for hid, info in self.active_habit_sessions.items():
                out[hid] = {
                    "session_id": info["session_id"],
                    "start_ts": info["start_ts"],
                    "elapsed_sec": max(0.0, now - info["start_ts"]),
                    "window_title": info["window_title"],
                }
            return out

    def get_live_state(self) -> Dict[str, Any]:
        with self._lock:
            now = time.time()
            session_elapsed = (
                max(0.0, now - self.current_start_ts)
                if self.current_session_id is not None
                else 0.0
            )
            settings = self.db.get_all_settings()
            return {
                "timestamp": now,
                "is_idle": self.is_idle,
                "idle_seconds": round(self.idle_seconds, 1),
                "idle_threshold_sec": settings["idle_threshold_sec"],
                "active_session_id": self.current_session_id,
                "process_name": self.current_process,
                "exe_path": self.current_exe_path,
                "window_title": self.current_title,
                "session_start_ts": self.current_start_ts,
                "session_elapsed_sec": round(session_elapsed, 1),
                "active_habit_ids": list(self.active_habit_sessions.keys()),
                "status_note": self.last_status_note,
            }

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            now = time.time()
            delta = now - self._last_tick_ts

            with self._lock:
                settings = self.db.get_all_settings()
                idle_threshold = max(15, int(settings["idle_threshold_sec"]))
                idle_sec = get_idle_seconds()
                self.idle_seconds = idle_sec

                # 1. Detect System Sleep / Hibernate (time jump > 15s on a 1s loop)
                if delta > 15.0:
                    self._end_current_window(self._last_tick_ts, reason="sleep")
                    self._end_all_habit_sessions(self._last_tick_ts, reason="sleep")
                    self.last_status_note = f"Auto-ended sessions on PC Sleep ({int(delta)}s)"
                    self.is_idle = idle_sec >= idle_threshold
                    self._last_tick_ts = now
                    self._notify()
                    self._stop_event.wait(1.0)
                    continue

                # 2. Detect Idle / AFK (no mouse/keyboard input)
                if idle_sec >= idle_threshold:
                    if not self.is_idle:
                        self.is_idle = True
                        last_active_ts = now - idle_sec
                        if self.current_session_id is not None:
                            self._end_current_window(
                                max(self.current_start_ts, last_active_ts), reason="idle"
                            )
                        self._end_all_habit_sessions(last_active_ts, reason="idle")
                        self.last_status_note = f"Idle ({int(idle_sec)}s) — sessions auto-ended"
                    self._last_tick_ts = now
                    self._notify()
                    self._stop_event.wait(1.0)
                    continue

                # User is active
                if self.is_idle:
                    self.is_idle = False
                    self.last_status_note = "Activity resumed"

                # 3. Inspect foreground window & running processes
                proc, exe_path, title = get_active_window_info()
                today_str = datetime.fromtimestamp(now).strftime("%Y-%m-%d")

                if proc.lower() == "lockapp.exe":
                    self._end_current_window(now, reason="idle")
                    self._end_all_habit_sessions(now, reason="idle")
                    self.last_status_note = "Screen locked — sessions ended"
                    self._last_tick_ts = now
                    self._notify()
                    self._stop_event.wait(1.0)
                    continue

                # 4. Update general foreground window session
                if proc and proc.lower() not in IGNORED_PROCESSES:
                    same_process = (
                        self.current_session_id is not None
                        and self.current_process.lower() == proc.lower()
                    )
                    same_day = self.current_date_str == today_str
                    if not same_process or not same_day:
                        if self.current_session_id is not None:
                            reason = "switched" if same_day else "midnight"
                            self._end_current_window(now, reason=reason)
                        self._start_new_window(proc, exe_path, title, now)
                        self.last_status_note = f"Tracking {proc}"
                    else:
                        self.current_title = title or self.current_title
                        self.db.update_session(
                            self.current_session_id,
                            end_ts=now,
                            window_title=self.current_title,
                        )

                # 5. Update dedicated Habit sessions (open-app & focus modes)
                running_procs = get_running_process_names()
                window_titles = get_open_window_title_map()
                self._sync_habit_sessions(
                    now=now,
                    today_str=today_str,
                    fg_proc=proc,
                    fg_title=title,
                    running_procs=running_procs,
                    window_titles=window_titles,
                )

                self._heartbeat_tick += 1
                if self._heartbeat_tick % 10 == 0:
                    self.db.update_local_device_heartbeat(
                        active_app="" if self.is_idle else self.current_process,
                        active_title="" if self.is_idle else self.current_title,
                    )

                self._last_tick_ts = now
                self._notify()

            self._stop_event.wait(1.0)

    def _notify(self) -> None:
        if self.on_tick:
            try:
                self.on_tick(self.get_live_state())
            except Exception:
                pass
