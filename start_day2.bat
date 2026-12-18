@echo off
rem Day 2 (unattended): repeat 2 of both configs (run-to-run variation), then the knowledge-failure DIAGNOSTIC. Safe to double-click again after a restart:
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

echo ==== start %date% %time% ==== >> results\eval_log.txt
.venv\Scripts\python.exe -m main.run_eval --config baseline --repeat 2 >> results\eval_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_eval --config efficient --repeat 2 >> results\eval_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_diagnostic --config baseline  >> results\eval_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_diagnostic --config efficient >> results\eval_log.txt 2>&1
echo ==== end %date% %time% ==== >> results\eval_log.txt
echo Done. See results\eval_log.txt
pause
