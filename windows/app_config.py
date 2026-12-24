import os
import secrets
import shutil
import socket
import sys
import uuid
from pathlib import Path

APP_NAME = "HabitPulse"
APP_DISPLAY_NAME = "Habit Pulse"
APP_VERSION = "1.2.0"
APP_PUBLISHER = "Habit Pulse Studio"
SERVER_HOST = "0.0.0.0"
LOCAL_HOST = "127.0.0.1"
SERVER_PORT = int(os.environ.get("HABIT_PULSE_PORT", "8765"))

# Default update feed URL (can be changed anytime in App Settings -> Auto Update)
# Supports either a GitHub Releases API URL:
#   https://api.github.com/repos/<user>/<repo>/releases/latest
# or a direct JSON manifest URL:
#   https://<your-host>/manifest.json
DEFAULT_UPDATE_URL = "TheCasualGinas/habit-pulse"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_resource_dir() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).parent


def get_app_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).parent
    return Path(__file__).parent


def get_data_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    data_dir = base / APP_NAME
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_db_path() -> Path:
    data_dir = get_data_dir()
    target_db = data_dir / "habit_pulse.db"

    # One-time seamless migration from dev folder DB so user keeps existing habits/sessions
    if not target_db.exists():
        legacy_candidates = [
            Path(__file__).parent / "habit_pulse.db",
            get_app_dir() / "habit_pulse.db",
        ]
        for legacy in legacy_candidates:
            if legacy.exists() and legacy.resolve() != target_db.resolve():
                try:
                    shutil.copy2(legacy, target_db)
                    for suffix in ("-wal", "-shm"):
                        sidecar = Path(str(legacy) + suffix)
                        if sidecar.exists():
                            shutil.copy2(sidecar, Path(str(target_db) + suffix))
                    break
                except Exception:
                    pass
    return target_db


def get_static_dir() -> Path:
    return get_resource_dir() / "static"


def get_icon_path() -> Path:
    return get_resource_dir() / "assets" / "habit_pulse.ico"


def get_or_create_device_id() -> str:
    id_file = get_data_dir() / "device_id.txt"
    if id_file.exists():
        val = id_file.read_text(encoding="utf-8").strip()
        if val:
            return val
    new_id = f"win-{uuid.uuid4().hex[:10]}"
    id_file.write_text(new_id, encoding="utf-8")
    return new_id


def get_device_name() -> str:
    return socket.gethostname() or "Windows PC"


def generate_sync_pin() -> str:
    return "".join(secrets.choice("0123456789") for _ in range(6))


def get_lan_ips() -> list[str]:
    ips: list[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        primary = s.getsockname()[0]
        s.close()
        if primary and not primary.startswith("127."):
            ips.append(primary)
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips or ["127.0.0.1"]
