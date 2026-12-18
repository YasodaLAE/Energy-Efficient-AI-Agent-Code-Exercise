@echo off
rem TONIGHT, one double-click, strictly one step after another: (1) prompt v5 on the 8 DEV cases,
rem (2) self-test of the knowledge-failure diagnostic on 1 case (chain stops if it fails),
rem (3) test repeat 2 baseline + efficient (frozen v4), (4) the diagnostic, baseline + efficient. Safe to double-click again after a restart:
rem finished cases are skipped. Output goes to results\tonight_log.txt.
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

echo ==== tonight start %date% %time% ==== >> results\tonight_log.txt
tasklist /fi "imagename eq python.exe" | find /i "python.exe" >nul
if not errorlevel 1 (
    echo A Python program is already running - another run or Jupyter. Close it, then double-click again. >> results\tonight_log.txt
    echo A Python program is already running - another run or Jupyter. Close it, then double-click again.
    pause
    exit /b 1
)
echo ---- 1 dev v5 >> results\tonight_log.txt
.venv\Scripts\python.exe -m main.compare_models --prompts v5 qwen3:1.7b qwen3:4b-instruct-2507-q4_K_M >> results\tonight_log.txt 2>&1
echo ==== dev v5 end %date% %time% ==== >> results\dev_v5_log.txt
echo ---- 2 diagnostic self-test >> results\tonight_log.txt
.venv\Scripts\python.exe -m main.run_diagnostic --config efficient --selftest >> results\tonight_log.txt 2>&1
if errorlevel 1 (
    echo ==== STOPPED: diagnostic self-test failed, see above. Steps 3-4 not run. %date% %time% ==== >> results\tonight_log.txt
    goto end
)
echo ---- 3 repeat 2 >> results\tonight_log.txt
.venv\Scripts\python.exe -m main.run_eval --config baseline --repeat 2 >> results\tonight_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_eval --config efficient --repeat 2 >> results\tonight_log.txt 2>&1
echo ---- 4 diagnostic >> results\tonight_log.txt
.venv\Scripts\python.exe -m main.run_diagnostic --config baseline >> results\tonight_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_diagnostic --config efficient >> results\tonight_log.txt 2>&1
echo ==== tonight end %date% %time% ==== >> results\tonight_log.txt
:end
echo Finished. See results\tonight_log.txt
pause
