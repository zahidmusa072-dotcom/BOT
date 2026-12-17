@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Laat de laatste 50 regels van de bot-log op de server zien.
if not exist "deploy\server-ip.txt" ( echo Eerst upload.bat draaien. & pause & exit /b 1 )
set /p IP=<"deploy\server-ip.txt"
set "IP=%IP: =%"
ssh -i "%USERPROFILE%\.ssh\oracle.key" -o StrictHostKeyChecking=accept-new ubuntu@%IP% "systemctl --no-pager status sensa | head -n 5; echo; journalctl -u sensa -n 50 --no-pager"
pause
