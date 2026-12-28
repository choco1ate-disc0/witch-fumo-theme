@echo off
chcp 65001 >nul
cd /d "%~dp0"
uv run --offline --python 3.12 --with pyside6-essentials --with pillow python "%~dp0fumo_pet.py"
if errorlevel 1 (
  uv run --python 3.12 --with pyside6-essentials --with pillow python "%~dp0fumo_pet.py"
)
