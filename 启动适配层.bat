@echo off
chcp 65001 >nul
set "HERE=%~dp0"
set "M7A=%HERE%"

if not exist "%M7A%main.py" (
    for %%P in ("%HERE%..") do set "M7A=%%~fP\"
)
if not exist "%M7A%main.py" (
    echo [m7a-adapter] 未找到 March7thAssistant 根目录，请把本文件夹放到小助手目录内。
    pause
    exit /b 1
)

where python >nul 2>nul
if errorlevel 1 (
    where py >nul 2>nul
    if errorlevel 1 (
        echo [m7a-adapter] 未找到 Python，请先安装 Python 3.12+ 并加入 PATH。
        pause
        exit /b 1
    )
    py -3 "%HERE%launch.py" --m7a-dir "%M7A%" --entry app %*
) else (
    python "%HERE%launch.py" --m7a-dir "%M7A%" --entry app %*
)

if errorlevel 1 pause
