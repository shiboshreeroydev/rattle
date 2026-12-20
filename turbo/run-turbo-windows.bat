@echo off
rem Rattle Turbo - Fork Upgrade v4.0.0 (Windows launcher)
rem Turbo itself runs natively on Windows with Python 3.10+.
rem The Rattle compiler targets x86-64 Linux only: build/run it in WSL2.
setlocal
cd /d "%~dp0.."
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 turbo\rattle_turbo.py %*
) else (
  python turbo\rattle_turbo.py %*
)
exit /b %errorlevel%
