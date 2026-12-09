@echo off
setlocal
set "BACKEND_PYTHON=%~dp0backend\.venv-stage1\Scripts\python.exe"
if not exist "%BACKEND_PYTHON%" (
    echo Backend environment missing. Follow the Windows setup instructions in README.md.
    exit /b 1
)
echo ============================================
echo  Decision Twin AI - Quick Start Script
echo ============================================
echo.

REM Start backend in a new window
echo [1/2] Starting Backend (FastAPI on port 8000)...
start "DecisionTwin Backend" /D "%~dp0backend" cmd /k ""%BACKEND_PYTHON%" -m uvicorn app.main:app --port 8000 --reload"

REM Wait a moment for backend to start
timeout /t 3 /nobreak >nul

REM Start frontend in a new window
echo [2/2] Starting Frontend (Vite on port 5173)...
start "DecisionTwin Frontend" /D "%~dp0frontend" cmd /k "npm.cmd run dev"

echo.
echo ============================================
echo  Server windows opened. Check each window for startup errors.
echo  Backend:  http://localhost:8000
echo  Frontend: http://localhost:5173
echo  API Docs: http://localhost:8000/docs
echo ============================================
echo.
echo Press any key to open the app in browser...
pause >nul
start http://localhost:5173
