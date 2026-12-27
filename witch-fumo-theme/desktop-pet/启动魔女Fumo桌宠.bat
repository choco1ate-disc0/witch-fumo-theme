@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "UV_BIN="
if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV_BIN=%USERPROFILE%\.local\bin\uv.exe"
if "%UV_BIN%"=="" (
  where uv >nul 2>&1 && set "UV_BIN=uv"
)
if "%UV_BIN%"=="" (
  echo ============================================================
  echo  未检测到 uv 运行工具，悬浮桌宠需要 uv 自动配置 Python 环境。
  echo  可按回车自动安装 uv，或关闭本窗口后自行安装：
  echo    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  echo ============================================================
  set /p "DO_INSTALL=是否立即自动安装 uv？(Y/N，默认 Y): "
  if /i "%DO_INSTALL%"=="N" exit /b 1
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  if exist "%USERPROFILE%\.local\bin\uv.exe" (
    set "UV_BIN=%USERPROFILE%\.local\bin\uv.exe"
  ) else (
    where uv >nul 2>&1 && set "UV_BIN=uv"
  )
)
if "%UV_BIN%"=="" (
  echo 安装未完成或未找到 uv，请重启终端后重试。
  pause
  exit /b 1
)
echo 正在启动魔女 Fumo 悬浮桌宠...
echo （首次运行需自动下载 Python 3.12 与界面组件，大约 30-60 秒，之后即可秒开）
"%UV_BIN%" run --python 3.12 --with pyside6-essentials --with pillow python "%~dp0fumo_pet.py"
if errorlevel 1 (
  echo.
  echo 启动遇到问题，请检查上方报错信息或网络连接。
  pause
)
