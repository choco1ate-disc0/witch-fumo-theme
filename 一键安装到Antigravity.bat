@echo off
chcp 65001 >nul
setlocal
set "SRC=%~dp0witch-fumo-theme"
set "DST=%USERPROFILE%\.gemini\config\plugins\witch-fumo-theme"

echo ============================================================
echo   魔女 Fumo 主题与悬浮桌宠 v1.4.0 - 一键安装 / 升级程序
echo ============================================================
echo.
if not exist "%SRC%\plugin.json" (
  echo [错误] 未找到 witch-fumo-theme 文件夹，请先将压缩包完整解压后再运行本脚本。
  pause
  exit /b 1
)

if not exist "%USERPROFILE%\.gemini\config\plugins" (
  mkdir "%USERPROFILE%\.gemini\config\plugins"
)

echo 正在安装（升级时自动保留您的本地点赞与位置存档）到:
echo   %DST%
echo.
robocopy "%SRC%" "%DST%" /E /NFL /NDL /NJH /NJS /NC /NS /NP /XD __pycache__ /XF pet-prefs.json pet.log >nul
if errorlevel 8 (
  echo [错误] 文件复制失败，请检查目标目录权限或关闭正在运行的桌宠后重试。
  pause
  exit /b 1
)

echo [完成] 插件与明暗双模式 2K 壁纸主题 v1.4.0 已安装到位！
echo.
echo 下一步在 Antigravity 中启用主题：
echo   1. 打开 Settings ^> Appearance ^> Preset（或插件页 Themes）
echo   2. 选择「魔女 Fumo 主题」并点击 Apply（自动适配深浅模式）
echo.
set /p "RUN_PET=是否现在启动桌面悬浮 Fumo 玩偶？(Y/N，默认 Y): "
if /i not "%RUN_PET%"=="N" (
  start "" "%DST%\desktop-pet\启动魔女Fumo桌宠.bat"
)
echo.
echo 安装已全部完成，按任意键关闭此窗口。
pause >nul
