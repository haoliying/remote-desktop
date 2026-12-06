@echo off
chcp 65001 >nul
REM Windows 服务端常驻部署脚本（NSSM 方式）
REM 需先把 nssm.exe 放到本目录，或使用已打包的 remotedesk-server.exe 直接运行

set APP_DIR=%~dp0..
set PORT=8000

echo ==^> 安装 Python 依赖
python -m pip install -r "%APP_DIR%\requirements.txt"

echo ==^> 生成配置（若不存在）
if not exist "%APP_DIR%\server\config.json" (
  echo { > "%APP_DIR%\server\config.json"
  echo   "token": "change-me-to-a-strong-token", >> "%APP_DIR%\server\config.json"
  echo   "host": "0.0.0.0", >> "%APP_DIR%\server\config.json"
  echo   "port": %PORT%, >> "%APP_DIR%\server\config.json"
  echo   "max_hosts": 200 >> "%APP_DIR%\server\config.json"
  echo } >> "%APP_DIR%\server\config.json"
  echo 已生成配置，请修改 token 为强口令！
)

echo.
echo 请选择启动方式：
echo   [1] 直接运行窗口（测试用）
echo   [2] 用 NSSM 安装为 Windows 服务（常驻，需 nssm.exe）
set /p CHOICE=输入 1 或 2: 

if "%CHOICE%"=="1" (
  cd /d "%APP_DIR%\server"
  python -m uvicorn main:app --host 0.0.0.0 --port %PORT% --ws-max-size 8388608
)

if "%CHOICE%"=="2" (
  if not exist "%~dp0nssm.exe" (
    echo 未找到 nssm.exe，请从 https://nssm.cc/download 下载并放到 scripts 目录
    pause
    exit /b 1
  )
  "%~dp0nssm.exe" install RemoteDeskServer python
  "%~dp0nssm.exe" set RemoteDeskServer AppParameters "-m uvicorn main:app --host 0.0.0.0 --port %PORT% --ws-max-size 8388608"
  "%~dp0nssm.exe" set RemoteDeskServer AppDirectory "%APP_DIR%\server"
  "%~dp0nssm.exe" set RemoteDeskServer DisplayName "RemoteDesk Relay Server"
  "%~dp0nssm.exe" set RemoteDeskServer Start SERVICE_AUTO_START
  "%~dp0nssm.exe" start RemoteDeskServer
  echo 服务已安装并启动。管理命令：
  echo   nssm stop RemoteDeskServer / nssm remove RemoteDeskServer
)

pause
