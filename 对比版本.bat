@echo off
call "%~dp0tools\launch.cmd" compare
exit /b %errorlevel%
