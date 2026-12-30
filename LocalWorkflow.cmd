@echo off
setlocal
if "%~1"=="" (
  py -3.14 -I -B "%~dp0dashboard.py"
) else (
  py -3.14 -I -B "%~dp0flow.py" %*
)
exit /b %errorlevel%
