#!/bin/bash
# Linux 服务端常驻部署脚本（systemd）—— 基于随包附带的编译二进制运行
# 用法: 解压 tar 后进入解压目录，执行: sudo bash scripts/install-server-linux.sh
# 说明: 本脚本不需要系统安装 Python 依赖，二进制已自带运行环境（glibc 2.31+）。
set -e

# 定位解压根目录（本脚本位于 <root>/scripts/ 下）
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT_DIR/remotedesk-server/remotedesk-server"
CFG="$ROOT_DIR/server/config.json"
SERVICE_USER="${SUDO_USER:-root}"
PORT="${RD_PORT:-8000}"

echo "==> 解压根目录: $ROOT_DIR"

if [ ! -x "$BIN" ]; then
  echo "错误: 未找到服务端二进制 $BIN" >&2
  echo "请确认已完整解压 remotedesk-linux-x86_64.tar.gz（包内应含 remotedesk-server/ 目录）" >&2
  exit 1
fi
chmod +x "$BIN"

# glibc 版本预检（二进制最低要求 2.31）
SYS_GLIBC="$(ldd --version 2>&1 | head -1 | grep -oE '[0-9]+\.[0-9]+' | tail -1)"
if [ -n "$SYS_GLIBC" ]; then
  echo "==> 系统 glibc: $SYS_GLIBC（要求 >= 2.31）"
  awk -v need="$SYS_GLIBC" 'BEGIN{
    split(need,a,"."); split("2.31",b,".");
    if (a[1]<b[1] || (a[1]==b[1] && a[2]<b[2])) {
      print "错误: glibc 版本过低，无法运行本二进制" > "/dev/stderr"; exit 1
    }
  }'
fi

mkdir -p "$ROOT_DIR/server"
echo "==> 生成配置（若不存在）"
if [ ! -f "$CFG" ]; then
  TOKEN=$(head -c 24 /dev/urandom | base64 | tr -dc 'a-zA-Z0-9' | head -c 20)
  cat > "$CFG" <<EOF
{
  "token": "$TOKEN",
  "host": "0.0.0.0",
  "port": $PORT,
  "max_hosts": 200
}
EOF
  echo "已生成随机访问口令（请妥善保存并告知客户端）: $TOKEN"
else
  echo "配置已存在，保留原配置: $CFG"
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
WorkingDirectory=$ROOT_DIR
Environment=RD_CONFIG=$CFG
Environment=PYTHONUNBUFFERED=1
ExecStart=$BIN
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable remotedesk-server
systemctl restart remotedesk-server

echo "==> 完成。服务状态："
systemctl status remotedesk-server --no-pager || true
echo ""
echo "常用命令："
echo "  sudo systemctl status remotedesk-server   # 查看状态"
echo "  sudo systemctl restart remotedesk-server  # 重启"
echo "  sudo journalctl -u remotedesk-server -f   # 实时日志"
echo "  curl http://服务器IP:$PORT/api/health     # 健康检查"
echo ""
echo "注意: 二进制自带运行环境，无需 pip 安装任何依赖。若需纯源码运行，见 README。"
echo "生产环境强烈建议在前面加 Nginx 反向代理并启用 HTTPS/WSS。"
