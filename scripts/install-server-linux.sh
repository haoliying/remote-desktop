#!/bin/bash
# Linux 服务端常驻部署脚本（systemd）
# 用法: sudo bash install-server-linux.sh
set -e

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SERVICE_USER="${SUDO_USER:-root}"
PORT="${RD_PORT:-8000}"

echo "==> 安装 Python 依赖"
python3 -m pip install -r "$APP_DIR/requirements.txt"

echo "==> 生成配置（若不存在）"
if [ ! -f "$APP_DIR/server/config.json" ]; then
  TOKEN=$(head -c 24 /dev/urandom | base64 | tr -dc 'a-zA-Z0-9' | head -c 20)
  cat > "$APP_DIR/server/config.json" <<EOF
{
  "token": "$TOKEN",
  "host": "0.0.0.0",
  "port": $PORT,
  "max_hosts": 200
}
EOF
  echo "已生成随机访问口令（请妥善保存并告知客户端）: $TOKEN"
fi

echo "==> 创建 systemd 服务"
cat > /etc/systemd/system/remotedesk-server.service <<EOF
[Unit]
Description=RemoteDesk Relay Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$SERVICE_USER
WorkingDirectory=$APP_DIR/server
ExecStart=/usr/bin/python3 -m uvicorn main:app --host 0.0.0.0 --port $PORT --ws-max-size 8388608
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable remotedesk-server
systemctl start remotedesk-server

echo "==> 完成。服务状态："
systemctl status remotedesk-server --no-pager
echo ""
echo "常用命令："
echo "  sudo systemctl status remotedesk-server   # 查看状态"
echo "  sudo systemctl restart remotedesk-server  # 重启"
echo "  sudo journalctl -u remotedesk-server -f   # 实时日志"
echo "  http://服务器IP:$PORT/api/health          # 健康检查"
echo ""
echo "生产环境强烈建议在前面加 Nginx 反向代理并启用 HTTPS/WSS。"
