@echo off
title EarnNaija
echo.
echo  Installing dependencies...
pip install flask werkzeug requests python-dotenv --quiet
echo.
echo  Starting EarnNaija...
echo  Open your browser at: http://localhost:5001
echo  Admin login: admin@earnnaija.com / EarnNaija@Admin2024
echo.
python app.py
pause
