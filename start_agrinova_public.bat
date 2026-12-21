@echo off
title AgriNova Smart Farm Care (Public Internet Launcher)
cd /d "%~dp0"
echo Starting AgriNova Production WSGI Server on http://127.0.0.1:5000 ...
start "AgriNova Server" cmd /k ""C:\Users\chira\AppData\Local\Programs\Python\Python312\python.exe" "%~dp0wsgi.py""
timeout /t 4 /nobreak >nul
echo Launching Cloudflare Public HTTPS Tunnel...
"%~dp0cloudflared.exe" tunnel --url http://127.0.0.1:5000 --edge-ip-version 4 --protocol http2 --retries 3 --no-autoupdate
pause
