@echo off
title ChefBot - Meal Planner Agent
rem Double-click this file to start ChefBot. Keep this window open while you use the app.
cd /d "%~dp0"

rem 1. Python environment (created + installed automatically the first time)
if not exist venv\Scripts\activate.bat (
    echo First start: creating the Python environment, this takes a minute...
    python -m venv venv
    call venv\Scripts\activate.bat
    pip install -r requirements.txt
) else (
    call venv\Scripts\activate.bat
)

rem 2. Ollama: start it if it is not running yet
ollama list >nul 2>&1 || start "Ollama" /min ollama serve

rem 3. Open the browser a few seconds after the server starts
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:5000"

rem 4. Start the app (add a model name to use another one, e.g. python app.py qwen2.5:7b)
echo Starting ChefBot... the browser opens by itself. Close this window to stop the app.
python app.py

echo.
echo ChefBot stopped. If you see an error above, copy it and ask for help.
pause
