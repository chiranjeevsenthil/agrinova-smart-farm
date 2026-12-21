@echo off
title AgriNova Smart Farm Care Server
cd /d "%~dp0"
echo Starting AgriNova Smart Farm Care (Production WSGI Server)...
start "" http://127.0.0.1:5000/
"C:\Users\chira\AppData\Local\Programs\Python\Python312\python.exe" "%~dp0wsgi.py"
pause
