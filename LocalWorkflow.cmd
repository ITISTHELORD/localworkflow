@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0runtime\python.exe" goto :source
if "%~1"=="" goto :dashboard
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0flow.py" %*
goto :done
:dashboard
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0dashboard.py"
goto :done
:source
if "%~1"=="" goto :source_dashboard
py -3.14 -I -B -X utf8 "%~dp0flow.py" %*
goto :done
:source_dashboard
py -3.14 -I -B -X utf8 "%~dp0dashboard.py"
:done
exit /b %errorlevel%
