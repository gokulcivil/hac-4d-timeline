@echo off
setlocal
cd /d "%~dp0"

set DEFAULT_URL=https://github.com/gokulcivil/hac-4d-timeline.git
echo ========================================================
echo   PUSH DJANGO 4D TIMELINE TO GITHUB
echo ========================================================
echo.
set /p REPO_URL="Enter GitHub Repo URL (press Enter for %DEFAULT_URL%): "
if "%REPO_URL%"=="" set REPO_URL=%DEFAULT_URL%

git remote remove origin >nul 2>&1
git remote add origin "%REPO_URL%"
git branch -M main
echo.
echo Pushing to %REPO_URL% ...
git push -u origin main
pause
