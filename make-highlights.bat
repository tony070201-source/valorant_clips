@echo off
chcp 65001 >nul
title Valorant highlights
cd /d "%~dp0"
set PYTHONUTF8=1
set "PY="

rem ---- find a Python (Anaconda first) ----
if exist "%USERPROFILE%\.conda\environments.txt" for /f "usebackq delims=" %%L in ("%USERPROFILE%\.conda\environments.txt") do call :try "%%L"
call :try "%USERPROFILE%\anaconda3"
call :try "%LOCALAPPDATA%\anaconda3"
call :try "%ProgramData%\anaconda3"
call :try "C:\anaconda3"
call :try "D:\anaconda3"
call :try "%USERPROFILE%\miniconda3"
call :try "%ProgramData%\miniconda3"
for %%V in (314 313 312 311 310 39) do call :try "%LOCALAPPDATA%\Programs\Python\Python%%V"
for /f "delims=" %%P in ('where python 2^>nul') do call :try "%%~dpP."
if defined PY goto run

echo.
echo  Python was not found on this computer.
echo  Install Python 3.8 or newer from https://www.python.org/downloads/
echo  and tick "Add python.exe to PATH". Then double-click this file again.
echo.
pause
exit /b 1

:run
echo Python: %PY%\python.exe
echo.
set "PATH=%PY%;%PY%\Library\bin;%PY%\Scripts;%PATH%"
"%PY%\python.exe" "%~dp0valorant_highlights.py" %*
echo.
pause
exit /b

:try
if defined PY exit /b
if not exist "%~1\python.exe" exit /b
"%~1\python.exe" -c "import sys;sys.exit(sys.version_info<(3,8))" >nul 2>nul
if errorlevel 1 exit /b
set "PY=%~1"
exit /b
