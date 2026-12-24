import os
import shutil
import subprocess
import sys
import threading
import time
import winreg
import zipfile
from pathlib import Path
from typing import Callable, Optional

from app_config import APP_DISPLAY_NAME, APP_NAME, APP_PUBLISHER, APP_VERSION

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}"


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).parent


def get_payload_zip() -> Path:
    return get_base_dir() / "app_payload.zip"


def get_default_install_dir() -> Path:
    local = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    return local / APP_NAME / "app"


def get_desktop_dir() -> Path:
    # Respect redirected Desktop via PowerShell Shell Folder if possible
    try:
        out = subprocess.check_output(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                "[Environment]::GetFolderPath('Desktop')",
            ],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            text=True,
            timeout=5,
        ).strip()
        if out and Path(out).exists():
            return Path(out)
    except Exception:
        pass
    return Path.home() / "Desktop"


def get_start_menu_dir() -> Path:
    appdata = Path(os.environ.get("APPDATA", str(Path.home())))
    return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_DISPLAY_NAME


def create_shortcut(lnk_path: Path, target_exe: Path, icon_path: Path, work_dir: Path, desc: str) -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{str(lnk_path)}');"
        f"$s.TargetPath = '{str(target_exe)}';"
        f"$s.WorkingDirectory = '{str(work_dir)}';"
        f"$s.IconLocation = '{str(icon_path)}';"
        f"$s.Description = '{desc}';"
        f"$s.Save()"
    )
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        check=False,
        timeout=15,
    )


def stop_running_habit_pulse(wait_pid: Optional[int] = None) -> None:
    if wait_pid:
        deadline = time.time() + 12.0
        while time.time() < deadline:
            res = subprocess.run(
                ["tasklist", "/FI", f"PID eq {wait_pid}", "/NH"],
                capture_output=True,
                text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
            if str(wait_pid) not in (res.stdout or ""):
                break
            time.sleep(0.35)

    # Ensure any running HabitPulse.exe is gracefully closed before replacing binaries
    subprocess.run(
        ["taskkill", "/IM", f"{APP_NAME}.exe", "/F"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
    )
    time.sleep(0.5)


def register_startup(exe_path: Path, enabled: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, f'"{exe_path}" --minimized')
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


def register_uninstall_entry(install_dir: Path, exe_path: Path, uninstaller_cmd: str) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_DISPLAY_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(exe_path))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, uninstaller_cmd)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def write_uninstaller_script(data_root: Path, install_dir: Path) -> Path:
    uninst = data_root / "uninstall.bat"
    desktop_lnk = get_desktop_dir() / f"{APP_DISPLAY_NAME}.lnk"
    start_menu_dir = get_start_menu_dir()
    uninst.write_text(
        f"""@echo off
title Uninstall {APP_DISPLAY_NAME}
echo Stopping {APP_DISPLAY_NAME}...
taskkill /IM {APP_NAME}.exe /F >nul 2>&1
timeout /t 1 /nobreak >nul
echo Removing Windows Startup and Installed Apps entries...
reg delete "HKCU\\{RUN_KEY}" /v "{APP_NAME}" /f >nul 2>&1
reg delete "HKCU\\{UNINSTALL_KEY}" /f >nul 2>&1
echo Removing shortcuts...
del /f /q "{desktop_lnk}" >nul 2>&1
rmdir /s /q "{start_menu_dir}" >nul 2>&1
echo Removing application files (your habit database in %LOCALAPPDATA%\\{APP_NAME}\\habit_pulse.db is preserved)...
rmdir /s /q "{install_dir}" >nul 2>&1
echo {APP_DISPLAY_NAME} has been uninstalled.
pause
""",
        encoding="utf-8",
    )
    return uninst


def perform_install(
    install_dir: Path,
    enable_startup: bool,
    create_desktop: bool,
    create_start_menu: bool,
    launch_after: bool,
    wait_pid: Optional[int] = None,
    on_progress: Optional[Callable[[int, str], None]] = None,
) -> Path:
    def report(pct: int, text: str) -> None:
        if on_progress:
            on_progress(pct, text)

    payload = get_payload_zip()
    if not payload.exists():
        raise FileNotFoundError(f"Không tìm thấy gói cài đặt: {payload}")

    report(8, "Đang dừng tiến trình Habit Pulse cũ (nếu có)...")
    stop_running_habit_pulse(wait_pid=wait_pid)

    report(18, "Đang chuẩn bị thư mục cài đặt...")
    install_dir.parent.mkdir(parents=True, exist_ok=True)
    if install_dir.exists():
        shutil.rmtree(install_dir, ignore_errors=True)
        time.sleep(0.3)
    install_dir.mkdir(parents=True, exist_ok=True)

    report(28, "Đang giải nén ứng dụng Habit Pulse...")
    with zipfile.ZipFile(payload, "r") as zf:
        members = zf.infolist()
        total = max(1, len(members))
        for idx, member in enumerate(members, start=1):
            zf.extract(member, install_dir)
            if idx % 10 == 0 or idx == total:
                pct = 28 + int((idx / total) * 52)
                report(pct, f"Đang cài đặt tệp ({idx}/{total})...")

    exe_path = install_dir / f"{APP_NAME}.exe"
    icon_path = install_dir / "_internal" / "assets" / "habit_pulse.ico"
    if not icon_path.exists():
        icon_path = exe_path

    report(84, "Đang đăng ký Windows Startup & Installed Apps...")
    register_startup(exe_path, enable_startup)

    uninst_bat = write_uninstaller_script(install_dir.parent, install_dir)
    register_uninstall_entry(install_dir, exe_path, f'"{uninst_bat}"')

    if create_desktop:
        report(90, "Đang tạo shortcut trên Desktop...")
        create_shortcut(
            get_desktop_dir() / f"{APP_DISPLAY_NAME}.lnk",
            exe_path,
            icon_path,
            install_dir,
            f"{APP_DISPLAY_NAME} — PC Activity & Habit Engine",
        )

    if create_start_menu:
        report(94, "Đang tạo shortcut trong Start Menu...")
        sm_dir = get_start_menu_dir()
        create_shortcut(
            sm_dir / f"{APP_DISPLAY_NAME}.lnk",
            exe_path,
            icon_path,
            install_dir,
            f"{APP_DISPLAY_NAME} — PC Activity & Habit Engine",
        )
        create_shortcut(
            sm_dir / f"Uninstall {APP_DISPLAY_NAME}.lnk",
            uninst_bat,
            icon_path,
            install_dir.parent,
            f"Uninstall {APP_DISPLAY_NAME}",
        )

    report(100, f"Đã cài đặt thành công {APP_DISPLAY_NAME} v{APP_VERSION}!")

    if launch_after and exe_path.exists():
        creation_flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
        subprocess.Popen([str(exe_path)], cwd=str(install_dir), close_fds=True, creationflags=creation_flags)

    return exe_path


def run_gui_installer() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(f"{APP_DISPLAY_NAME} v{APP_VERSION} — Setup")
    root.geometry("540x430")
    root.resizable(False, False)
    root.configure(bg="#0b0f19")

    ico = get_base_dir() / "habit_pulse.ico"
    if ico.exists():
        try:
            root.iconbitmap(str(ico))
        except Exception:
            pass

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(
        "Neon.Horizontal.TProgressbar",
        troughcolor="#161d2f",
        background="#10f5a0",
        bordercolor="#161d2f",
        lightcolor="#10f5a0",
        darkcolor="#00e5ff",
        thickness=12,
    )

    header = tk.Frame(root, bg="#111727", padx=22, pady=18)
    header.pack(fill="x")
    tk.Label(
        header,
        text=f"HABIT PULSE  v{APP_VERSION}",
        font=("Segoe UI", 16, "bold"),
        fg="#10f5a0",
        bg="#111727",
    ).pack(anchor="w")
    tk.Label(
        header,
        text="Windows Activity & Habit Engine — Tự chạy ngầm System Tray & Auto-Update",
        font=("Segoe UI", 9),
        fg="#a4b0cc",
        bg="#111727",
    ).pack(anchor="w", pady=(4, 0))

    body = tk.Frame(root, bg="#0b0f19", padx=22, pady=16)
    body.pack(fill="both", expand=True)

    tk.Label(
        body,
        text="THƯ MỤC CÀI ĐẶT",
        font=("Segoe UI", 8, "bold"),
        fg="#667494",
        bg="#0b0f19",
    ).pack(anchor="w")

    dir_var = tk.StringVar(value=str(get_default_install_dir()))
    dir_row = tk.Frame(body, bg="#0b0f19")
    dir_row.pack(fill="x", pady=(5, 14))
    dir_entry = tk.Entry(
        dir_row,
        textvariable=dir_var,
        font=("Segoe UI", 9),
        bg="#151b2b",
        fg="#f4f7ff",
        insertbackground="#10f5a0",
        relief="flat",
        bd=6,
    )
    dir_entry.pack(side="left", fill="x", expand=True)

    def browse_dir():
        chosen = filedialog.askdirectory(initialdir=dir_var.get())
        if chosen:
            dir_var.set(chosen)

    tk.Button(
        dir_row,
        text="Chọn...",
        command=browse_dir,
        bg="#1d253a",
        fg="#f4f7ff",
        activebackground="#2a3552",
        activeforeground="#ffffff",
        relief="flat",
        padx=12,
        pady=5,
        cursor="hand2",
    ).pack(side="left", padx=(8, 0))

    startup_var = tk.BooleanVar(value=True)
    desktop_var = tk.BooleanVar(value=True)
    startmenu_var = tk.BooleanVar(value=True)
    launch_var = tk.BooleanVar(value=True)

    cb_cfg = dict(
        bg="#0b0f19",
        fg="#e5ecff",
        selectcolor="#151b2b",
        activebackground="#0b0f19",
        activeforeground="#10f5a0",
        font=("Segoe UI", 9),
        cursor="hand2",
    )
    tk.Checkbutton(body, text="Tự bật cùng Windows (chạy ngầm ở System Tray 24/7)", variable=startup_var, **cb_cfg).pack(anchor="w", pady=3)
    tk.Checkbutton(body, text="Tạo shortcut trên Desktop", variable=desktop_var, **cb_cfg).pack(anchor="w", pady=3)
    tk.Checkbutton(body, text="Tạo shortcut trong Start Menu", variable=startmenu_var, **cb_cfg).pack(anchor="w", pady=3)
    tk.Checkbutton(body, text="Mở Habit Pulse ngay sau khi cài đặt xong", variable=launch_var, **cb_cfg).pack(anchor="w", pady=3)

    status_var = tk.StringVar(value="Sẵn sàng cài đặt. Dữ liệu habit lưu an toàn tại %LOCALAPPDATA%\\HabitPulse.")
    tk.Label(
        body,
        textvariable=status_var,
        font=("Segoe UI", 8),
        fg="#a4b0cc",
        bg="#0b0f19",
        wraplength=490,
        justify="left",
    ).pack(anchor="w", pady=(16, 6))

    pbar = ttk.Progressbar(body, style="Neon.Horizontal.TProgressbar", maximum=100, value=0)
    pbar.pack(fill="x")

    btn_row = tk.Frame(body, bg="#0b0f19")
    btn_row.pack(fill="x", pady=(18, 0))

    install_btn = tk.Button(
        btn_row,
        text="CÀI ĐẶT NGAY",
        font=("Segoe UI", 10, "bold"),
        bg="#10f5a0",
        fg="#04140e",
        activebackground="#00d4aa",
        relief="flat",
        padx=22,
        pady=9,
        cursor="hand2",
    )
    install_btn.pack(side="right")

    cancel_btn = tk.Button(
        btn_row,
        text="Hủy",
        font=("Segoe UI", 9),
        bg="#151b2b",
        fg="#a4b0cc",
        activebackground="#1d253a",
        relief="flat",
        padx=16,
        pady=9,
        command=root.destroy,
        cursor="hand2",
    )
    cancel_btn.pack(side="right", padx=(0, 10))

    def start_install():
        install_btn.configure(state="disabled", text="ĐANG CÀI ĐẶT...")
        cancel_btn.configure(state="disabled")
        target = Path(dir_var.get().strip() or str(get_default_install_dir()))

        def worker():
            try:
                perform_install(
                    install_dir=target,
                    enable_startup=startup_var.get(),
                    create_desktop=desktop_var.get(),
                    create_start_menu=startmenu_var.get(),
                    launch_after=launch_var.get(),
                    on_progress=lambda pct, msg: root.after(0, lambda: (pbar.configure(value=pct), status_var.set(msg))),
                )
                root.after(
                    0,
                    lambda: (
                        install_btn.configure(state="normal", text="HOÀN TẤT", command=root.destroy),
                        messagebox.showinfo(
                            APP_DISPLAY_NAME,
                            f"Đã cài đặt {APP_DISPLAY_NAME} v{APP_VERSION} thành công!\n\nApp chạy ngầm ở khay hệ thống (System Tray) khi bạn bấm X.",
                        ),
                        root.destroy(),
                    ),
                )
            except Exception as exc:
                root.after(
                    0,
                    lambda: (
                        install_btn.configure(state="normal", text="THỬ LẠI"),
                        cancel_btn.configure(state="normal"),
                        status_var.set(f"Lỗi cài đặt: {exc}"),
                        messagebox.showerror("Lỗi cài đặt", str(exc)),
                    ),
                )

        threading.Thread(target=worker, daemon=True).start()

    install_btn.configure(command=start_install)
    root.mainloop()


def main() -> None:
    args_lower = [a.lower() for a in sys.argv[1:]]
    silent = "/silent" in args_lower or "--silent" in args_lower
    launch = "/launch" in args_lower or "--launch" in args_lower
    wait_pid = None
    for a in sys.argv[1:]:
        if a.lower().startswith("/waitpid="):
            try:
                wait_pid = int(a.split("=", 1)[1])
            except ValueError:
                pass

    if silent:
        # Silent mode (used by Auto-Updater or scripted deployment)
        # Preserve existing startup choice if already set, default True
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
                winreg.QueryValueEx(k, APP_NAME)
                keep_startup = True
        except OSError:
            keep_startup = True

        perform_install(
            install_dir=get_default_install_dir(),
            enable_startup=keep_startup,
            create_desktop=True,
            create_start_menu=True,
            launch_after=launch or True,
            wait_pid=wait_pid,
        )
        return

    run_gui_installer()


if __name__ == "__main__":
    main()
