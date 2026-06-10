@echo off
echo ========================================
echo   PR学习打卡 - 启动代理服务器
echo   代理B站API绕过CORS · 端口 8081
echo ========================================
echo.
echo 正在启动服务器...
echo 浏览器将自动打开 http://localhost:8081/pr-learning-tracker.html
echo 按 Ctrl+C 停止服务器
echo.

start "" http://localhost:8081/pr-learning-tracker.html
cd /d "%~dp0"
python3 server.py 2>nul || python server.py
pause
