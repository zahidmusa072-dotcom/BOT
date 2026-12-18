@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
title SECURE naar de server

rem Zet de bot (de nieuwste versie in deze map) op je Oracle-server en herstart hem daar.
rem Eerste keer: vraagt het IP van je server en installeert alles op de server.

set "KEY=%USERPROFILE%\.ssh\oracle.key"
set "SSH=ssh -i "%KEY%" -o StrictHostKeyChecking=accept-new"
set "SCP=scp -i "%KEY%" -o StrictHostKeyChecking=accept-new"

if not exist "%KEY%" (
    echo  [FOUT] Sleutel niet gevonden: %KEY%
    echo  Doe eerst stap 3 uit het stappenplan ^(sleutel naar .ssh\oracle.key^).
    goto fail
)
if not exist "sensa\.env" (
    echo  [FOUT] sensa\.env ontbreekt. Start eerst een keer start.bat om je token in te vullen.
    goto fail
)
if not exist "deploy\server-ip.txt" (
    set /p "IP=  Public IP van je Oracle-server: "
    > "deploy\server-ip.txt" echo !IP!
)
set /p IP=<"deploy\server-ip.txt"
set "IP=%IP: =%"
set "HOST=ubuntu@%IP%"

echo.
echo  [1/4] Pakket maken...
set "PKG=%TEMP%\sensa-upload.tgz"
if exist "%PKG%" del "%PKG%"
tar -czf "%PKG%" --exclude=__pycache__ --exclude=*.pyc bot.py requirements.txt cogs core assets dashboard sensa tools deploy || goto fail

echo  [2/4] Uploaden naar %IP%...
%SSH% %HOST% "mkdir -p ~/sensa-bot/data" || goto fail
%SCP% "%PKG%" %HOST%:~/sensa-upload.tgz || goto fail

rem De database (cash, levels, instellingen) gaat alleen de eerste keer mee; daarna leeft hij op de server.
if exist "data\sensa.db" (
    %SSH% %HOST% "test -f ~/sensa-bot/data/sensa.db" >nul 2>nul
    if errorlevel 1 (
        echo  [3/4] Eerste keer: je database gaat mee naar de server...
        %SCP% "data\sensa.db" %HOST%:~/sensa-bot/data/sensa.db || goto fail
    ) else (
        echo  [3/4] Database staat al op de server, die blijft zoals hij is.
    )
) else (
    echo  [3/4] Geen lokale database, de server begint met een nieuwe.
)

echo  [4/4] Installeren en herstarten op de server ^(de eerste keer duurt dit een paar minuten^)...
%SSH% %HOST% "tar -xzf ~/sensa-upload.tgz -C ~/sensa-bot && rm ~/sensa-upload.tgz && bash ~/sensa-bot/deploy/server-setup.sh" || goto fail
del "%PKG%" >nul 2>nul

echo.
echo  Klaar! SECURE draait nu op de server. Zet de bot op je pc uit, anders reageert hij dubbel.
echo.
pause
exit /b 0

:fail
echo.
echo  Er ging iets mis. Maak een screenshot van dit venster.
echo.
pause
exit /b 1
