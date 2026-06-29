@echo off
chcp 65001 >nul
title 测试用例管理平台

echo ============================================
echo   测试用例生成与管理平台 - 启动脚本
echo ============================================
echo.

REM 获取本机 IP（局域网地址）
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do (
    set LAN_IP=%%a
    set LAN_IP=!LAN_IP: =!
    goto :found_ip
)
:found_ip

REM 检查 Python
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未找到 Python，请先安装 Python 3.9+
    echo 下载地址：https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [1/3] 安装后端依赖...
cd /d "%~dp0backend"
pip install -r requirements.txt -q 2>nul
echo        依赖安装完成

echo.
echo [2/3] 启动后端服务...
start "TestCasePlatform-API" cmd /c "title 后端服务-勿关闭 && cd /d \"%~dp0backend\" && python -m uvicorn main:app --host 0.0.0.0 --port 8000"

echo [3/3] 等待服务启动...
timeout /t 4 /nobreak >nul

echo.
echo ============================================
echo   启动完成！访问地址：
echo.
echo   本机访问：  http://localhost:8000
if defined LAN_IP echo   局域网访问：http://!LAN_IP!:8000
echo.
echo   API 文档：  http://localhost:8000/docs
echo ============================================
echo.
echo 📌 将局域网地址分享给同事，即可共同使用
echo 📌 请勿关闭后端服务窗口
echo.

REM 自动打开浏览器
start "" http://localhost:8000

pause
