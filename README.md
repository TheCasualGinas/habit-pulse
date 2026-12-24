# ⚡ Habit Pulse — Windows & Android Activity & Habit Engine

Ứng dụng theo dõi thời gian sử dụng ứng dụng và xây dựng thói quen đa thiết bị (**Windows + Android**), giao diện Game HUD đồng nhất phông Geometric Sans-serif (`Outfit`).

## 📥 Tải xuống & Cài đặt nhanh (1-Click)

Truy cập trang [**GitHub Releases (Latest)**](https://github.com/TheCasualGinas/habit-pulse/releases/latest):

| Nền tảng | File cài đặt | Tính năng nổi bật |
| --- | --- | --- |
| **Windows 10/11** | `HabitPulse-Setup-1.2.0.exe` | Cài đặt native, chạy ngầm ở **System Tray**, tự khởi động cùng Windows, tự động kết thúc session khi **Idle / PC Sleep**, hỗ trợ **Auto-Update có xác nhận**. |
| **Android 8.0+** | `HabitPulse-Android-1.2.0.apk` | Chỉ dùng **`UsageStatsManager` (Usage Access)** — **KHÔNG dùng Accessibility Service / Overlay** nên **100% an toàn với app ngân hàng**, hỗ trợ **Auto-Update APK có xác nhận**. |

---

## ✨ Tính năng nổi bật

* **Quy tắc 2 phút → 30 phút & Lưới 30 ô (Mốc ngày 14 ★):**
  * **Ngày 1 → 14:** Chỉ cần đạt **2 phút cơ bản** để hoàn thành ô ngày đó (tạo đà không bị nản), sau 2 phút thanh tiến độ tự chuyển sang chế độ **Bonus Charge (→ 30 phút)** để cày thêm XP & đánh dấu **✦ MAX**.
  * **Ô số 14 ★:** Mốc đánh dấu thói quen đã được thiết lập (`★ HABIT FORMED`).
  * **Ngày 15 → 30:** Tự nâng lên mốc mục tiêu chính (mặc định 30 phút, tùy chỉnh tự do).
* **Tự bật timer & log chi tiết từng phiên mở/đóng:**
  * Trên Windows: mở app gắn Habit (ví dụ `FL64.exe`) là timer tự chạy (hỗ trợ cả chế độ `OPEN APP` lẫn `FOCUS ONLY`), tự động chốt session khi đóng app, **Idle (không thao tác chuột/phím)**, khóa màn hình hoặc **PC Sleep**.
  * Trên Android: đọc chính xác từng phiên mở/đóng app từ hệ điều hành, tự ngắt khi tắt màn hình (`SLEEP`).
* **Xem cả thiết bị hiện tại & các thiết bị khác (Multi-Device):**
  * Thanh chuyển nhanh **`🌐 ALL DEVICES`** / **`💻 Windows PC`** / **`📱 Android`** đồng bộ trên cả PC lẫn điện thoại.
* **Đồng bộ xuyên mạng 4G/5G/Wi-Fi (2 cách):**
  1. **Syncthing Folder Sync *(Khuyên dùng — Miễn phí 100%, không cần thuê server)*:** Mỗi thiết bị chỉ ghi 1 file `devices/<device_id>.json` riêng nên **0% xung đột file**. Chia sẻ chung 1 thư mục qua **Syncthing** (Windows) & **Syncthing-Fork** (Android), chọn thư mục đó trong mục **SYNC** của cả 2 app.
  2. **Cloud Sync Relay Server:** Deploy thư mục `sync-server/` miễn phí lên Render (có sẵn `render.yaml`) hoặc Docker/VPS, nhập chung URL & PIN trên cả Windows và Android.
* **Auto-Update có xác nhận (Windows & Android):**
  * Mặc định đã trỏ sẵn về `TheCasualGinas/habit-pulse`. Khi có bản phát hành mới, app hiển thị thông báo & changelog — chỉ tải về và cài đè (giữ nguyên 100% dữ liệu) sau khi bạn ấn **Xác nhận cập nhật**.

---

## 📂 Cấu trúc mã nguồn

* `windows/` — Ứng dụng Windows Desktop (Python + Win32 API + SQLite + WebView2 + System Tray + Setup Installer).
* `android/` — Ứng dụng Android Native (Kotlin + `UsageStatsManager` + `WorkManager` + SAF Syncthing + APK Auto-Updater).
* `sync-server/` — Cloud Sync Relay Server độc lập (Python stdlib, `Dockerfile`, `render.yaml`).
