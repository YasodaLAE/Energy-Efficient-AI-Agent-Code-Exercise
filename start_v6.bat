@echo off
rem POST-HOC v6 (Mon 14): (1) v6 on the 8 DEV cases, both models; (2) pre-registered gate main\v6_gate.py;
rem (3) only if it passes: 25 FRESH test cases (seed 44), v4 AND v6 for both configs. Resumable: double-click again.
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

echo ==== v6 start %date% %time% ==== >> results\v6_log.txt
tasklist /fi "imagename eq python.exe" | find /i "python.exe" >nul
if not errorlevel 1 (
    echo A Python program is already running - another run or Jupyter. Close it, then double-click again. >> results\v6_log.txt
    echo A Python program is already running - another run or Jupyter. Close it, then double-click again.
    pause
    exit /b 1
)
echo ---- 1 dev v6 >> results\v6_log.txt
.venv\Scripts\python.exe -m main.compare_models --prompts v6 qwen3:1.7b qwen3:4b-instruct-2507-q4_K_M >> results\v6_log.txt 2>&1
echo ---- 2 gate >> results\v6_log.txt
.venv\Scripts\python.exe -m main.v6_gate >> results\v6_log.txt 2>&1
if errorlevel 1 (
    echo ==== v6 NOT passed by the pre-registered rule - fresh-case runs skipped. %date% %time% ==== >> results\v6_log.txt
    goto end
)
echo ---- 3 fresh cases >> results\v6_log.txt
if not exist eval\test_cases_fresh_v6.csv .venv\Scripts\python.exe -m main.select_test_cases --seed 44 --out eval/test_cases_fresh_v6.csv --exclude eval/test_cases.csv eval/dev_cases.csv >> results\v6_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_eval --config baseline --prompt v4 --cases eval/test_cases_fresh_v6.csv >> results\v6_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_eval --config baseline --prompt v6 --cases eval/test_cases_fresh_v6.csv >> results\v6_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_eval --config efficient --prompt v4 --cases eval/test_cases_fresh_v6.csv >> results\v6_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_eval --config efficient --prompt v6 --cases eval/test_cases_fresh_v6.csv >> results\v6_log.txt 2>&1
echo ==== v6 end %date% %time% ==== >> results\v6_log.txt
:end
echo Finished. See results\v6_log.txt
pause
