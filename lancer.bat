@echo off
chcp 65001 >nul
title FRONT LINE - serveur
cd /d "%~dp0"
where python >nul 2>nul || (echo Python n'est pas installe. Installe-le depuis https://www.python.org/downloads/ en cochant "Add Python to PATH". & pause & exit /b)
echo Installation / verification d'aiohttp...
python -m pip install --quiet --disable-pip-version-check aiohttp
start "" http://localhost:8080
python server.py
pause
