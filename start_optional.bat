@echo off
rem OPTIONAL post-hoc run. Double-click any time: it WAITS until start_tonight.bat has finished, then
rem applies the pre-registered rule in main\v5_gate.py (development cases only). Only if v5 is clearly better
rem does it draw 25 FRESH test cases (seed 43, none used before) and run v5 for baseline and efficient.
rem Labelled post-hoc: designed after seeing the first test results. Resumable; output in results\optional_log.txt.
cd /d "%~dp0"
set PYTHONWARNINGS=ignore
echo Waiting for start_tonight.bat to finish...
:wait_chain
findstr /c:"tonight end" /c:"STOPPED" results\tonight_log.txt >nul 2>&1
if errorlevel 1 (
    timeout /t 60 /nobreak >nul
    goto wait_chain
)
echo ==== optional start %date% %time% ==== >> results\optional_log.txt
.venv\Scripts\python.exe -m main.v5_gate >> results\optional_log.txt 2>&1
if errorlevel 1 (
    echo ==== v5 NOT adopted by the pre-registered rule - nothing else run. %date% %time% ==== >> results\optional_log.txt
    goto end
)
if not exist eval\test_cases_fresh.csv .venv\Scripts\python.exe -m main.select_test_cases --seed 43 --out eval/test_cases_fresh.csv --exclude eval/test_cases.csv eval/dev_cases.csv >> results\optional_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_eval --config baseline --prompt v5 --cases eval/test_cases_fresh.csv >> results\optional_log.txt 2>&1
.venv\Scripts\python.exe -m main.run_eval --config efficient --prompt v5 --cases eval/test_cases_fresh.csv >> results\optional_log.txt 2>&1
echo ==== optional end %date% %time% ==== >> results\optional_log.txt
:end
echo Finished. See results\optional_log.txt
pause
