import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from app_config import APP_NAME, APP_VERSION

ROOT = Path(__file__).parent
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
PY = str(VENV_PY if VENV_PY.exists() else Path(sys.executable))
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
RELEASE_DIR = ROOT / "release"


def run(cmd: list[str]) -> None:
    print(">>", " ".join(cmd))
    subprocess.run(cmd, cwd=str(ROOT), check=True)


def zip_directory(src_dir: Path, zip_path: Path) -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in src_dir.rglob("*"):
            if file_path.is_file():
                rel = file_path.relative_to(src_dir)
                zf.write(file_path, arcname=str(rel))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    print(f"=== Building {APP_NAME} v{APP_VERSION} Windows Desktop + Installer ===")

    # 1. Generate crisp multi-size ICO + PNG icon
    run([PY, str(ROOT / "make_icon.py")])
    ico_path = ROOT / "assets" / "habit_pulse.ico"

    # Clean previous build outputs
    for d in (DIST_DIR, BUILD_DIR):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)

    # 2. Build main desktop app (HabitPulse.exe --onedir for instant startup)
    run(
        [
            PY,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--windowed",
            "--onedir",
            "--name",
            APP_NAME,
            "--icon",
            str(ico_path),
            "--add-data",
            f"{ROOT / 'static'};static",
            "--add-data",
            f"{ROOT / 'assets'};assets",
            "--hidden-import",
            "pystray._win32",
            "--hidden-import",
            "webview.platforms.edgechromium",
            "--hidden-import",
            "webview.platforms.winforms",
            "--collect-all",
            "webview",
            str(ROOT / "desktop_app.py"),
        ]
    )

    app_bundle_dir = DIST_DIR / APP_NAME
    if not (app_bundle_dir / f"{APP_NAME}.exe").exists():
        raise RuntimeError("Build failed: HabitPulse.exe not created.")

    # 3. Zip the app bundle into payload for the Setup executable
    payload_zip = BUILD_DIR / "app_payload.zip"
    print(f"Compressing app bundle -> {payload_zip}")
    zip_directory(app_bundle_dir, payload_zip)

    # 4. Build single-file Windows Installer: HabitPulse-Setup-<version>.exe
    setup_name = f"{APP_NAME}-Setup-{APP_VERSION}"
    run(
        [
            PY,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--windowed",
            "--onefile",
            "--name",
            setup_name,
            "--icon",
            str(ico_path),
            "--add-data",
            f"{payload_zip};.",
            "--add-data",
            f"{ico_path};.",
            str(ROOT / "installer_app.py"),
        ]
    )

    built_setup = DIST_DIR / f"{setup_name}.exe"
    final_setup = RELEASE_DIR / f"{setup_name}.exe"
    shutil.copy2(built_setup, final_setup)

    digest = sha256_file(final_setup)
    size_mb = final_setup.stat().st_size / (1024 * 1024)

    # 5. Write ready-to-host manifest.json for Auto-Update
    manifest = {
        "version": APP_VERSION,
        "published_at": datetime.now(timezone.utc).isoformat(),
        "notes": (
            f"Habit Pulse v{APP_VERSION}\n"
            "- Windows Desktop App chạy ngầm ở System Tray\n"
            "- Tự khởi động cùng Windows (Auto-Start)\n"
            "- Quy tắc 2 phút (14 ngày đầu) & mục tiêu 30 phút + mốc 14 ★\n"
            "- Tự động kết thúc session khi đóng app, Idle hoặc PC Sleep\n"
            "- Hỗ trợ Auto-Update kiểm tra phiên bản & xác nhận cập nhật"
        ),
        "download_url": f"https://github.com/TheCasualGinas/habit-pulse/releases/download/v{APP_VERSION}/{final_setup.name}",
        "sha256": digest,
    }
    manifest_path = RELEASE_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== BUILD SUCCESS ===")
    print(f"Installer : {final_setup} ({size_mb:.1f} MB)")
    print(f"SHA-256   : {digest}")
    print(f"Manifest  : {manifest_path}")


if __name__ == "__main__":
    main()
