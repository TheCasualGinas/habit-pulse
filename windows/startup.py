import os
import sys
import winreg
from pathlib import Path
from typing import Tuple

from app_config import APP_NAME, is_frozen

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def get_startup_command() -> str:
    """Build the command line that Windows executes on user logon."""
    if is_frozen():
        exe = Path(sys.executable).resolve()
        return f'"{exe}" --minimized'

    # Dev / source fallback
    py_dir = Path(sys.executable).parent
    pythonw = py_dir / "pythonw.exe"
    runner = pythonw if pythonw.exists() else Path(sys.executable)
    entry = Path(__file__).parent / "desktop_app.py"
    return f'"{runner}" "{entry}" --minimized'


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(str(val).strip())
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_autostart(enabled: bool) -> Tuple[bool, str]:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                cmd = get_startup_command()
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
                return True, "Đã bật tự khởi động cùng Windows"
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
                return True, "Đã tắt tự khởi động cùng Windows"
    except OSError as exc:
        return False, f"Không thể thay đổi cài đặt Windows Startup: {exc}"
