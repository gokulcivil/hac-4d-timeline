@echo off
title Push Afreximbank 4D Timeline to GitHub
cd /d "%~dp0"

echo ========================================================
echo   Pushing Django 4D Structural Timeline to GitHub
echo   Remote: https://github.com/gokulcivil/hac-4d-timeline.git
echo ========================================================
echo.

git status -s
git branch -M main
git push -u origin main

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [!] Push did not complete. Make sure the repository exists on GitHub:
    echo     1. Open https://github.com/new
    echo     2. Repository name: hac-4d-timeline
    echo     3. Leave "Add a README file" UNCHECKED and click "Create repository"
    echo     4. Re-run push_github.bat
) else (
    echo.
    echo [OK] Successfully pushed to https://github.com/gokulcivil/hac-4d-timeline
)
echo.
pause
