@echo off
rem Tries prompt v5 (findings before decision) on the 8 DEVELOPMENT cases, both models. Safe to double-click again after a restart:
rem finished cases are skipped. Output is also appended to results\eval_log.txt.
cd /d "%~dp0"
set PYTHONWARNINGS=ignore

curl -s http://localhost:11434/api/version >nul 2>&1
if errorlevel 1 (
    echo Starting Ollama...
    start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
)
:wait_ollama
curl -s http://localhost:11434/api/version >nul 2>&1
if errorlevel 1 (
    timeout /t 5 /nobreak >nul
    goto wait_ollama
)
echo Ollama is running.

echo ==== dev v5 start %date% %time% ==== >> results\dev_v5_log.txt
.venv\Scripts\python.exe -m main.compare_models --prompts v5 qwen3:1.7b qwen3:4b-instruct-2507-q4_K_M >> results\dev_v5_log.txt 2>&1
echo ==== dev v5 end %date% %time% ==== >> results\dev_v5_log.txt
echo Done. See results\dev_v5_log.txt
pause
