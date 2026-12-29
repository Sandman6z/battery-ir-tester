@echo off
chcp 65001 >nul
cd /d "%~dp0"

where uv >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到 uv，请先在 PowerShell 中安装 uv：
    echo   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    echo.
    pause
    exit /b 1
)

echo 正在启动锂电池内阻自动化测试工具 (SOP 6.2.4)...
uv run --no-dev python entry_point.py
if errorlevel 1 (
    echo.
    echo [错误] 程序异常退出，请查看上方报错信息或 logs 目录中的日志文件。
    pause
)
