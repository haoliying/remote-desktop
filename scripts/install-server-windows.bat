@echo off
chcp 65001 >nul
REM Windows 服务端常驻部署脚本（基于随包附带的 remotedesk-server.exe）
REM 用法: 解压后进入 scripts 目录，双击本脚本。无需安装 Python，exe 自带运行环境。

set "ROOT_DIR=%~dp0.."
set "BIN=%ROOT_DIR%\remotedesk-server\remotedesk-server.exe"
set "CFG=%ROOT_DIR%\server\config.json"
set PORT=8000

echo ==^> 解压根目录: %ROOT_DIR%

if not exist "%BIN%" (
  echo 错误: 未找到服务端二进制 %BIN%
  echo 请确认 remotedesk-server.exe 已放在 remotedesk-server 目录中
  pause
  exit /b 1
)

if not exist "%ROOT_DIR%\server" mkdir "%ROOT_DIR%\server"

echo ==^> 生成配置（若不存在）
if not exist "%CFG%" (
  REM 用 PowerShell 生成 20 位随机口令并写入 JSON
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$bytes = New-Object byte[] 24; [Security.Cryptography.RNGCryptoServiceProvider]::new().GetBytes($bytes);" ^
    "$tok = -join ($bytes | ForEach-Object { [char](65 + ($_ %% 26)) });" ^
    "$tok = $tok.Substring(0, [Math]::Min(20, $tok.Length));" ^
    "$json = @{ token=$tok; host='0.0.0.0'; port=%PORT%; max_hosts=200 } | ConvertTo-Json;" ^
    "[IO.File]::WriteAllText('%CFG%', $json, [Text.Encoding]::UTF8);" ^
    "Write-Host ('已生成随机访问口令: ' + $tok)"
) else (
  echo 配置已存在，保留原配置: %CFG%
)

echo.
echo 请选择启动方式：
echo   [1] 直接运行窗口（测试用）
echo   [2] 用 NSSM 安装为 Windows 服务（常驻，需先把 nssm.exe 放到本 scripts 目录）
set /p CHOICE=输入 1 或 2:

if "%CHOICE%"=="1" (
  set "RD_CONFIG=%CFG%"
  "%BIN%"
)

if "%CHOICE%"=="2" (
  if not exist "%~dp0nssm.exe" (
    echo 未找到 nssm.exe，请从 https://nssm.cc/download 下载并放到 scripts 目录
    pause
    exit /b 1
  )
  "%~dp0nssm.exe" install RemoteDeskServer "%BIN%"
  "%~dp0nssm.exe" set RemoteDeskServer AppDirectory "%ROOT_DIR%"
  "%~dp0nssm.exe" set RemoteDeskServer AppEnvironmentExtra "RD_CONFIG=%CFG%"
  "%~dp0nssm.exe" set RemoteDeskServer DisplayName "RemoteDesk Relay Server"
  "%~dp0nssm.exe" set RemoteDeskServer Start SERVICE_AUTO_START
  "%~dp0nssm.exe" start RemoteDeskServer
  echo 服务已安装并启动。管理命令：
  echo   nssm stop RemoteDeskServer  /  nssm remove RemoteDeskServer
)

pause
