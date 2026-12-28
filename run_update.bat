@echo off
cd /d "%~dp0"
python update_macro.py >> update.log 2>&1
