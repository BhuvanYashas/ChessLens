@echo off
setlocal
title ChessLens - Docker Launcher

rem Make sure the Docker CLI is available in this window, even if PATH
rem has not been refreshed since Docker Desktop was installed.
set "PATH=%ProgramFiles%\Docker\Docker\resources\bin;%PATH%"

echo ============================================
echo   ChessLens Docker Launcher
echo ============================================
echo.

if not exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" (
    echo ERROR: Docker Desktop was not found at:
    echo   %ProgramFiles%\Docker\Docker\Docker Desktop.exe
    echo.
    echo Please install Docker Desktop and try again.
    pause
    exit /b 1
)

echo [1/3] Starting Docker Desktop...
start "" "C:\Program Files\Docker\Docker\Docker Desktop.exe"
echo.

echo [2/3] Waiting for the Docker engine to be ready...
:wait_for_docker
docker info >nul 2>&1
if not errorlevel 1 goto docker_ready
timeout /t 5 /nobreak >nul
goto wait_for_docker

:docker_ready
echo       Docker engine is ready.
echo.

echo [3/3] Building and starting ChessLens...
echo.

cd /d "%~dp0"
docker compose up --build

echo.
echo ChessLens has stopped. Press any key to close this window.
pause >nul
endlocal
