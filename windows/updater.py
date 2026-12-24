import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from app_config import APP_NAME, APP_VERSION, get_app_dir, is_frozen


def parse_version(ver: str) -> Tuple[int, ...]:
    cleaned = re.sub(r"^[^0-9]*", "", str(ver or "0.0.0").strip())
    parts = re.split(r"[^0-9]+", cleaned)
    nums = [int(p) for p in parts if p.isdigit()]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def is_newer_version(remote_ver: str, local_ver: str = APP_VERSION) -> bool:
    return parse_version(remote_ver) > parse_version(local_ver)


class UpdateManager:
    """
    Handles version checks, user-confirmed downloads, SHA-256 verification,
    and silent in-place update + automatic restart on Windows.
    """

    def __init__(
        self,
        get_feed_url: Callable[[], str],
        on_request_exit: Optional[Callable[[], None]] = None,
    ) -> None:
        self._get_feed_url = get_feed_url
        self._on_request_exit = on_request_exit
        self._lock = threading.RLock()
        self._state: Dict[str, Any] = {
            "current_version": APP_VERSION,
            "status": "idle",  # idle | checking | available | up_to_date | downloading | verifying | installing | error
            "latest_version": APP_VERSION,
            "release_notes": "",
            "download_url": "",
            "sha256": "",
            "published_at": "",
            "progress_pct": 0,
            "downloaded_bytes": 0,
            "total_bytes": 0,
            "last_checked_ts": 0.0,
            "error": "",
            "feed_url": "",
        }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            snap = dict(self._state)
            snap["feed_url"] = self._get_feed_url()
            return snap

    def _set_state(self, **kwargs: Any) -> None:
        with self._lock:
            self._state.update(kwargs)

    def _normalize_feed_url(self, raw: str) -> str:
        val = (raw or "").strip()
        if not val:
            return ""
        # Shortcut: allow "owner/repo" -> GitHub Releases Latest API
        if re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", val):
            return f"https://api.github.com/repos/{val}/releases/latest"
        return val

    def _parse_manifest_payload(self, data: Dict[str, Any]) -> Dict[str, str]:
        # Case 1: GitHub Releases API payload
        if "tag_name" in data and "assets" in data:
            version = str(data.get("tag_name") or "").lstrip("vV").strip()
            notes = str(data.get("body") or "").strip()
            published_at = str(data.get("published_at") or "")
            download_url = ""
            assets = data.get("assets") or []
            # Prefer HabitPulse-Setup-*.exe, then any .exe, then .zip
            for matcher in (
                lambda n: "setup" in n and n.endswith(".exe"),
                lambda n: n.endswith(".exe"),
                lambda n: n.endswith(".zip"),
            ):
                for asset in assets:
                    name = str(asset.get("name") or "").lower()
                    if matcher(name):
                        download_url = str(asset.get("browser_download_url") or "")
                        break
                if download_url:
                    break
            return {
                "version": version,
                "notes": notes,
                "download_url": download_url,
                "sha256": "",
                "published_at": published_at,
            }

        # Case 2: Standard Habit Pulse JSON manifest
        return {
            "version": str(data.get("version") or "").lstrip("vV").strip(),
            "notes": str(data.get("notes") or data.get("changelog") or "").strip(),
            "download_url": str(data.get("download_url") or data.get("url") or "").strip(),
            "sha256": str(data.get("sha256") or "").strip().lower(),
            "published_at": str(data.get("published_at") or ""),
        }

    def check_for_updates(self, override_url: Optional[str] = None) -> Dict[str, Any]:
        raw_url = override_url if override_url is not None else self._get_feed_url()
        url = self._normalize_feed_url(raw_url)
        if not url:
            self._set_state(
                status="error",
                error="Chưa cấu hình Update URL (nhập GitHub repo 'user/repo' hoặc URL manifest.json).",
                last_checked_ts=time.time(),
            )
            return self.get_status()

        self._set_state(status="checking", error="", progress_pct=0)
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": f"{APP_NAME}/{APP_VERSION}",
                    "Accept": "application/vnd.github+json, application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = resp.read().decode("utf-8")
            payload = json.loads(raw)
            info = self._parse_manifest_payload(payload)
            remote_ver = info["version"]
            if not remote_ver:
                raise ValueError("Manifest không chứa trường 'version' hợp lệ.")

            if is_newer_version(remote_ver, APP_VERSION):
                self._set_state(
                    status="available",
                    latest_version=remote_ver,
                    release_notes=info["notes"] or f"Phiên bản mới v{remote_ver} đã sẵn sàng.",
                    download_url=info["download_url"],
                    sha256=info["sha256"],
                    published_at=info["published_at"],
                    last_checked_ts=time.time(),
                    error="",
                )
            else:
                self._set_state(
                    status="up_to_date",
                    latest_version=remote_ver,
                    release_notes=info["notes"],
                    download_url=info["download_url"],
                    sha256=info["sha256"],
                    published_at=info["published_at"],
                    last_checked_ts=time.time(),
                    error="",
                )
        except urllib.error.URLError as exc:
            self._set_state(
                status="error",
                error=f"Không kết nối được máy chủ cập nhật: {exc.reason}",
                last_checked_ts=time.time(),
            )
        except Exception as exc:
            self._set_state(
                status="error",
                error=f"Lỗi kiểm tra cập nhật: {exc}",
                last_checked_ts=time.time(),
            )
        return self.get_status()

    def start_update_install(self) -> Tuple[bool, str]:
        """Called ONLY after user clicks Confirm Update."""
        with self._lock:
            if self._state["status"] in ("downloading", "verifying", "installing"):
                return False, "Đang trong quá trình cập nhật."
            url = self._state.get("download_url", "").strip()
            version = self._state.get("latest_version", "")
            expected_sha = self._state.get("sha256", "").strip().lower()
            if not url:
                return False, "Không tìm thấy đường dẫn tải bản cài đặt trong manifest."

        t = threading.Thread(
            target=self._download_and_apply,
            args=(url, version, expected_sha),
            name="HabitPulseUpdater",
            daemon=True,
        )
        t.start()
        return True, f"Đang tải bản cập nhật v{version}..."

    def _download_and_apply(self, url: str, version: str, expected_sha: str) -> None:
        self._set_state(
            status="downloading",
            progress_pct=0,
            downloaded_bytes=0,
            total_bytes=0,
            error="",
        )
        try:
            temp_dir = Path(tempfile.gettempdir()) / f"{APP_NAME}Update"
            temp_dir.mkdir(parents=True, exist_ok=True)
            ext = ".zip" if url.lower().split("?")[0].endswith(".zip") else ".exe"
            dest_file = temp_dir / f"HabitPulse-Update-{version}{ext}"

            req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
            hasher = hashlib.sha256()

            with urllib.request.urlopen(req, timeout=60) as resp:
                total = int(resp.headers.get("Content-Length", "0") or "0")
                downloaded = 0
                self._set_state(total_bytes=total)
                with open(dest_file, "wb") as f:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        pct = int((downloaded / total) * 100) if total > 0 else 50
                        self._set_state(
                            downloaded_bytes=downloaded,
                            progress_pct=min(99, pct),
                        )

            self._set_state(status="verifying", progress_pct=100)
            actual_sha = hasher.hexdigest().lower()
            if expected_sha and actual_sha != expected_sha:
                dest_file.unlink(missing_ok=True)
                raise ValueError("Mã kiểm tra SHA-256 không khớp — hủy cập nhật để đảm bảo an toàn.")

            self._set_state(status="installing")
            pid = os.getpid()

            if ext == ".exe":
                # Launch our HabitPulse Setup executable in silent upgrade mode
                # It will wait for current PID, replace app files, and relaunch HabitPulse.exe
                creation_flags = (
                    getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                )
                subprocess.Popen(
                    [str(dest_file), "/SILENT", f"/WAITPID={pid}", "/LAUNCH"],
                    close_fds=True,
                    creationflags=creation_flags,
                )
            else:
                # ZIP package updater script
                app_dir = get_app_dir()
                exe_to_run = (
                    str(Path(sys.executable))
                    if is_frozen()
                    else str(app_dir / "start-habit-pulse.bat")
                )
                helper_ps1 = temp_dir / "apply_zip_update.ps1"
                helper_ps1.write_text(
                    f"""
$ErrorActionPreference = 'SilentlyContinue'
Wait-Process -Id {pid} -Timeout 15
Start-Sleep -Milliseconds 600
Expand-Archive -Path '{dest_file}' -DestinationPath '{app_dir}' -Force
Start-Process -FilePath '{exe_to_run}'
""",
                    encoding="utf-8",
                )
                subprocess.Popen(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-WindowStyle",
                        "Hidden",
                        "-File",
                        str(helper_ps1),
                    ],
                    close_fds=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                )

            # Give HTTP response/SSE a brief moment to send 'installing' status, then exit cleanly
            time.sleep(0.9)
            if self._on_request_exit:
                self._on_request_exit()
            else:
                os._exit(0)
        except Exception as exc:
            self._set_state(status="error", error=f"Cập nhật thất bại: {exc}")
