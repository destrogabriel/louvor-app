@echo off
cd /d "%~dp0"
title Louvor App - Servidor
".venv\Scripts\python.exe" manage.py runserver 0.0.0.0:8000
pause