# Habit Pulse — Windows Activity & Habit Engine

Ứng dụng Windows theo dõi thời gian sử dụng app trên PC, xây dựng thói quen theo **quy tắc 2 phút (14 ngày đầu) → mục tiêu 30 phút (ngày 15–30)** với lưới 30 ngày đánh dấu **mốc ngày 14 ★**, chạy ngầm ở **System Tray**, tự khởi động cùng Windows và hỗ trợ **Auto-Update có xác nhận**.

## Cài đặt trên Windows
1. Chạy file cài đặt: `release\HabitPulse-Setup-1.0.0.exe`
2. Mặc định trình cài đặt sẽ:
   - Cài ứng dụng vào `%LOCALAPPDATA%\HabitPulse\app`
   - Lưu dữ liệu SQLite riêng tại `%LOCALAPPDATA%\HabitPulse\habit_pulse.db` (không bị mất khi cập nhật hay gỡ cài đặt)
   - Bật **Tự khởi động cùng Windows** (chạy ngầm ở System Tray 24/7)
   - Tạo shortcut trên Desktop, Start Menu và mục gỡ cài đặt trong **Windows Settings → Installed Apps**

## Cách phát hành bản mới cho Auto-Update
1. Tăng `APP_VERSION` trong `app_config.py` (ví dụ `"1.0.0"` → `"1.1.0"`).
2. Chạy lệnh build lại bộ cài:
   ```powershell
   .\.venv\Scripts\python.exe build_release.py
   ```
3. Đăng tải `release\HabitPulse-Setup-1.1.0.exe` lên **GitHub Releases** (tag `v1.1.0`) — hoặc tải cả `.exe` và `release\manifest.json` lên máy chủ bất kỳ.
4. Trong ứng dụng **Habit Pulse**, bấm nút phiên bản `v1.0.0` trên góc phải HUD → nhập `username/repo` (hoặc URL `manifest.json`) → bấm **KIỂM TRA** → ấn **XÁC NHẬN CẬP NHẬT NGAY** để tự tải, cài đè và khởi động lại.
