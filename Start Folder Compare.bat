@echo off
setlocal
title Folder Compare

rem If this copy came from GitHub with Git, get the newest version first.
if defined FC_UPDATE goto after_update
if not exist "%~dp0.git" goto after_update
where git >nul 2>nul
if errorlevel 1 goto after_update
echo Checking GitHub for a newer version...
rem Never stop to ask for a password, and give up if the connection stalls.
set "GIT_TERMINAL_PROMPT=0"
set "GCM_INTERACTIVE=never"
rem The update can replace this file while it runs, so everything that follows it has
rem to be on this one line. It starts the new version of this file, then stops.
rem --ff-only means it never mixes GitHub's changes into changes made here.
(git -C "%~dp0." -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=10 pull --ff-only --quiet >nul 2>nul && set "FC_UPDATE=yes" || set "FC_UPDATE=no") & call "%~f0" & exit /b

:after_update
if "%FC_UPDATE%"=="yes" echo You have the newest version.
if "%FC_UPDATE%"=="no" echo Could not update, so this is the version you already had.
if "%FC_UPDATE%"=="no" echo You may be offline, or have changes that are not on GitHub yet.
echo.

if not exist "%~dp0folder_compare.py" goto not_extracted
if not exist "%~dp0compare.py" goto not_extracted
if not exist "%~dp0report.py" goto not_extracted
if not exist "%~dp0pdf_writer.py" goto not_extracted
if not exist "%~dp0r_template.R" goto not_extracted

rem Look for Anaconda in the usual places, then try any Python on the PATH.
set "PY="
call :try "%USERPROFILE%\anaconda3"
call :try "%USERPROFILE%\miniconda3"
call :try "%LOCALAPPDATA%\anaconda3"
call :try "%LOCALAPPDATA%\miniconda3"
call :try "C:\ProgramData\anaconda3"
call :try "C:\ProgramData\miniconda3"
if defined PY goto run

python -c "import sys, tkinter; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if errorlevel 1 goto no_python
set "PY=python"

:run
echo Folder Compare is opening.
echo.
echo Please leave this window open while you use it.
echo It closes by itself when you close Folder Compare.
"%PY%" -B "%~dp0folder_compare.py"
if errorlevel 1 goto failed
exit /b 0

:try
if defined PY exit /b 0
if not exist "%~1\python.exe" exit /b 0
"%~1\python.exe" -c "import sys, tkinter; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if errorlevel 1 exit /b 0
set "PY=%~1\python.exe"
exit /b 0

:not_extracted
echo Some of Folder Compare's files are missing.
echo.
echo If you opened this from inside the ZIP file, close this window,
echo right-click the ZIP file, choose "Extract All", and then open
echo "Start Folder Compare" from the new folder.
echo.
pause
exit /b 1

:no_python
echo Folder Compare needs Anaconda, and it could not be found on this computer.
echo.
echo It looked for anaconda3 and miniconda3 in:
echo   %USERPROFILE%
echo   %LOCALAPPDATA%
echo   C:\ProgramData
echo and then for any other Python 3.8 or newer.
echo.
echo If Anaconda is not installed, install it and try again.
echo If it is installed somewhere else, open "Anaconda Prompt" from the
echo Start menu, type  python  and a space, drag the file folder_compare.py
echo into that window, and press Enter.
echo.
pause
exit /b 1

:failed
echo.
echo Folder Compare stopped because of a problem. The message above says why.
echo None of your photos were changed.
echo.
pause
exit /b 1
