import ctypes
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw
import pystray
import webview

from app_config import (
    APP_DISPLAY_NAME,
    APP_VERSION,
    LOCAL_HOST,
    SERVER_PORT,
    get_icon_path,
)
from server import start_embedded_server
from startup import is_autostart_enabled, set_autostart

MUTEX_NAME = "Local\\HabitPulse_SingleInstance_Mutex_v1"
ERROR_ALREADY_EXISTS = 183
APP_URL = f"http://{LOCAL_HOST}:{SERVER_PORT}"


def acquire_single_instance_mutex():
    """Return mutex handle if this is the first instance, else None."""
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return None
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return handle


def notify_existing_instance_to_show() -> None:
    try:
        req = urllib.request.Request(f"{APP_URL}/api/window/show", method="POST", data=b"{}")
        urllib.request.urlopen(req, timeout=2)
    except Exception:
        pass


def load_tray_image() -> Image.Image:
    ico = get_icon_path()
    png = ico.with_suffix(".png")
    for candidate in (png, ico):
        if candidate.exists():
            try:
                return Image.open(candidate).convert("RGBA")
            except Exception:
                pass
    # Fallback drawn tray icon
    img = Image.new("RGBA", (64, 64), (11, 15, 25, 255))
    d = ImageDraw.Draw(img)
    d.polygon([(32, 10), (54, 32), (32, 54), (10, 32)], fill=(16, 245, 160, 255))
    return img


class DesktopHost:
    def __init__(self, start_minimized: bool = False) -> None:
        self.start_minimized = start_minimized
        self.window: Optional[webview.Window] = None
        self.tray: Optional[pystray.Icon] = None
        self._quitting = False
        self._ctx = None
        self._http_server = None

    def show_window(self) -> None:
        if self.window is None:
            return
        try:
            self.window.show()
            self.window.restore()
        except Exception:
            pass

    def hide_window(self) -> None:
        if self.window is None:
            return
        try:
            self.window.hide()
        except Exception:
            pass

    def _on_window_closing(self) -> bool:
        # Clicking X hides to System Tray so tracking stays running 24/7
        if not self._quitting:
            self.hide_window()
            return False
        return True

    def _toggle_autostart_from_tray(self, icon, item) -> None:
        current = is_autostart_enabled()
        set_autostart(not current)
        try:
            icon.update_menu()
        except Exception:
            pass

    def _check_update_from_tray(self, icon, item) -> None:
        self.show_window()
        if self.window is not None:
            try:
                self.window.evaluate_js("window.openUpdateModal && window.openUpdateModal(true);")
            except Exception:
                pass

    def quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True

        if self._ctx:
            try:
                self._ctx.stop()
            except Exception:
                pass
        if self._http_server:
            try:
                threading.Thread(target=self._http_server.shutdown, daemon=True).start()
            except Exception:
                pass
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        if self.window:
            try:
                self.window.destroy()
            except Exception:
                pass
        os._exit(0)

    def _start_tray(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem(
                f"Mở {APP_DISPLAY_NAME}",
                lambda icon, item: self.show_window(),
                default=True,
            ),
            pystray.MenuItem(
                "Tự bật cùng Windows",
                self._toggle_autostart_from_tray,
                checked=lambda item: is_autostart_enabled(),
            ),
            pystray.MenuItem(
                f"Kiểm tra cập nhật (v{APP_VERSION})",
                self._check_update_from_tray,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Thoát hoàn toàn",
                lambda icon, item: self.quit_app(),
            ),
        )
        self.tray = pystray.Icon(
            "HabitPulse",
            load_tray_image(),
            f"{APP_DISPLAY_NAME} v{APP_VERSION} — Đang theo dõi",
            menu=menu,
        )
        t = threading.Thread(target=self.tray.run, name="HabitPulseTray", daemon=True)
        t.start()

    def _auto_check_update_bg(self) -> None:
        time.sleep(4.0)
        if not self._ctx:
            return
        settings = self._ctx.db.get_all_settings()
        feed = (settings.get("update_feed_url") or "").strip()
        if settings.get("auto_check_updates") and feed:
            res = self._ctx.updater.check_for_updates()
            if res.get("status") == "available":
                # Surface window gently so user can confirm update
                self.show_window()

    def run(self) -> None:
        self._ctx, self._http_server, _ = start_embedded_server(
            on_show_window=self.show_window,
            on_quit_app=self.quit_app,
        )
        self._start_tray()

        threading.Thread(target=self._auto_check_update_bg, daemon=True).start()

        self.window = webview.create_window(
            title=f"{APP_DISPLAY_NAME} v{APP_VERSION}",
            url=APP_URL,
            width=1280,
            height=860,
            min_size=(940, 620),
            background_color="#080a10",
            hidden=self.start_minimized,
            text_select=True,
        )
        self.window.events.closing += self._on_window_closing

        # Start native WebView2 event loop on main thread
        icon_path = get_icon_path()
        webview.start(
            gui="edgechromium",
            icon=str(icon_path) if icon_path.exists() else None,
            debug=False,
        )


def main() -> None:
    mutex = acquire_single_instance_mutex()
    if not mutex:
        # App is already running (likely in System Tray) -> focus its window and exit
        notify_existing_instance_to_show()
        sys.exit(0)

    start_minimized = "--minimized" in sys.argv or "/minimized" in [a.lower() for a in sys.argv]
    host = DesktopHost(start_minimized=start_minimized)
    try:
        host.run()
    finally:
        ctypes.windll.kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
