@echo off
setlocal
cd /d "%~dp0"

echo ========================================================
echo   VERCEL DEPLOYMENT - DJANGO 4D TIMELINE ^& TRACKER
echo ========================================================
echo.
echo Checking Vercel login status...
call npx vercel whoami >nul 2>&1
if errorlevel 1 (
    echo You are not logged in to Vercel CLI yet.
    echo Opening Vercel login in your browser...
    call npx vercel login
)

echo.
echo Deploying django_4d_tracker to Vercel Production...
call npx vercel --prod
pause
