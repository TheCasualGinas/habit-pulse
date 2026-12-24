@echo off
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*habit-pulse*server.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo Habit Pulse background tracker stopped.
timeout /t 2 /nobreak >nul
