@echo off
cd /d "%~dp0"
echo Starting SpendSense AI...
py -m pip install -r requirements.txt
py app.py
pause
