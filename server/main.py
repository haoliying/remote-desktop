"""
远程桌面控制系统 - 轻量通道服务端（Relay Server）

设计定位：**服务端只是通道**。
  - 只解析握手/信令消息（注册、连接请求、授权确认、心跳）
  - 其余业务消息（屏幕、输入、文件传输）一律「透明转发」：
    服务端不解析其结构、不落盘、不缓存，内存占用与业务无关
  - 文件传输因此天然支持，服务端零改动、零存储

安全设计：
  - 被控端必须用户手动确认连接（无静默连接）
  - 密码一次性校验；服务端不保存任何文件与屏幕内容

基于 FastAPI + WebSocket，可打包为单文件 exe（Windows）或 tar（Linux）。
"""

import json
import os
import random
import string
import sys
from dataclasses import dataclass
from typing import Dict, Optional

# ---------- 配置（可用 config.json 或环境变量覆盖） ----------
def _load_config() -> dict:
    cfg = {
        "token": os.environ.get("RD_TOKEN", ""),          # 访问口令，空=不校验（仅内网用）
        "host": os.environ.get("RD_HOST", "0.0.0.0"),
        "port": int(os.environ.get("RD_PORT", "8000")),
        "max_hosts": int(os.environ.get("RD_MAX_HOSTS", "200")),
    }
    path = os.environ.get("RD_CONFIG", os.path.join(os.path.dirname(
        os.path.abspath(__file__)), "config.json"))
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                cfg.update({k: v for k, v in json.load(f).items() if k in cfg})
    except Exception:
        pass
    return cfg


CONFIG = _load_config()
ACCESS_TOKEN = str(CONFIG.get("token", "")).strip()

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse

from protocol import (
    SERVER_MESSAGES,
    MSG_REGISTERED, MSG_CONNECT_REQUEST, MSG_INCOMING, MSG_ACCEPT,
    MSG_REJECT, MSG_CONNECTED, MSG_PEER_DISCONNECTED, MSG_ERROR,
    MSG_DISCONNECT, make_msg, to_json, from_json,
)

app = FastAPI(title="RemoteDesk Relay", version="1.0.0")


def _resource_path(*parts: str) -> str:
    """兼容 PyInstaller 打包后的资源路径"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def gen_device_id() -> str:
    return "".join(random.choices(string.digits, k=9))


def gen_password() -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=6))


def gen_request_id() -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=12))


@dataclass
class HostSession:
    ws: WebSocket
    device_id: str
    password: str
    peer: Optional[WebSocket] = None


@dataclass
class PendingRequest:
    request_id: str
    controller_ws: WebSocket
    device_id: str
    controller_ip: str


class Manager:
    """仅维护连接拓扑，不接触任何业务数据"""

    def __init__(self):
        self.hosts: Dict[str, HostSession] = {}
        self.host_by_ws: Dict[WebSocket, HostSession] = {}
        self.pending: Dict[str, PendingRequest] = {}
        self.controller_to_host: Dict[WebSocket, WebSocket] = {}

    async def register_host(self, ws: WebSocket) -> HostSession:
        device_id = gen_device_id()
        while device_id in self.hosts:
            device_id = gen_device_id()
        session = HostSession(ws=ws, device_id=device_id, password=gen_password())
        self.hosts[device_id] = session
        self.host_by_ws[ws] = session
        return session

    async def unregister_host(self, ws: WebSocket):
        session = self.host_by_ws.pop(ws, None)
        if not session:
            return
        self.hosts.pop(session.device_id, None)
        for rid in [r for r, p in self.pending.items() if p.device_id == session.device_id]:
            req = self.pending.pop(rid)
            try:
                await req.controller_ws.send_text(
                    to_json(make_msg(MSG_REJECT, reason="对方设备已离线"))
                )
            except Exception:
                pass

    async def handle_connect_request(self, ws: WebSocket, device_id: str, password: str):
        device_id = (device_id or "").strip()
        password = (password or "").strip()
        session = self.hosts.get(device_id)
        if not session:
            await ws.send_text(to_json(make_msg(MSG_ERROR, reason="设备不在线，请核对设备 ID")))
            return
        if session.password != password:
            await ws.send_text(to_json(make_msg(MSG_ERROR, reason="密码错误")))
            return
        if session.peer:
            await ws.send_text(to_json(make_msg(MSG_ERROR, reason="该设备正在被其他会话控制")))
            return
        request_id = gen_request_id()
        ip = ws.client.host if ws.client else "unknown"
        self.pending[request_id] = PendingRequest(request_id, ws, device_id, ip)
        await session.ws.send_text(to_json(make_msg(
            MSG_INCOMING, request_id=request_id, controller_ip=ip,
            message=f"来自 {ip} 的用户请求远程控制您的设备",
        )))

    async def handle_accept(self, host_ws: WebSocket, request_id: str):
        req = self.pending.pop(request_id, None)
        if not req:
            await host_ws.send_text(to_json(make_msg(MSG_ERROR, reason="请求已过期或被取消")))
            return
        session = self.host_by_ws.get(host_ws)
        if not session or session.device_id != req.device_id:
            await host_ws.send_text(to_json(make_msg(MSG_ERROR, reason="会话不匹配")))
            return
        if session.peer:
            try:
                await req.controller_ws.send_text(to_json(make_msg(MSG_REJECT, reason="设备正忙")))
            except Exception:
                pass
            return
        session.peer = req.controller_ws
        self.controller_to_host[req.controller_ws] = host_ws
        await req.controller_ws.send_text(
            to_json(make_msg(MSG_CONNECTED, device_id=req.device_id))
        )
        await host_ws.send_text(
            to_json(make_msg(MSG_CONNECTED, message="已建立远程控制连接，可随时断开"))
        )

    async def handle_reject(self, host_ws: WebSocket, request_id: str):
        req = self.pending.pop(request_id, None)
        if req:
            try:
                await req.controller_ws.send_text(
                    to_json(make_msg(MSG_REJECT, reason="对方拒绝了您的连接请求"))
                )
            except Exception:
                pass

    def peer_of(self, ws: WebSocket) -> Optional[WebSocket]:
        """返回对端 WebSocket。业务消息只走这里，服务端不解析内容。"""
        if ws in self.controller_to_host:
            return self.controller_to_host[ws]
        session = self.host_by_ws.get(ws)
        return session.peer if session else None

    async def relay_raw(self, sender: WebSocket, raw: str):
        """透明转发原始报文（零解析、零存储）"""
        target = self.peer_of(sender)
        if not target:
            return
        try:
            await target.send_text(raw)
        except Exception:
            await self.disconnect_peer(target)

    async def disconnect_peer(self, ws: WebSocket):
        host_ws = self.controller_to_host.pop(ws, None)
        if host_ws:
            session = self.host_by_ws.get(host_ws)
            if session:
                session.peer = None
            try:
                await host_ws.send_text(to_json(make_msg(MSG_PEER_DISCONNECTED)))
            except Exception:
                pass
        for rid in [r for r, p in self.pending.items() if p.controller_ws == ws]:
            self.pending.pop(rid, None)
        session = self.host_by_ws.get(ws)
        if session and session.peer:
            ctrl = session.peer
            self.controller_to_host.pop(ctrl, None)
            try:
                await ctrl.send_text(to_json(make_msg(MSG_PEER_DISCONNECTED)))
            except Exception:
                pass


manager = Manager()


@app.get("/")
async def index():
    path = _resource_path("web", "index.html")
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "index.html")
    if os.path.exists(path):
        return FileResponse(path)
    return HTMLResponse("<h1>RemoteDesk Relay</h1><p>Web 控制台资源未找到。</p>")


@app.get("/api/health")
async def health():
    return {"status": "ok", "role": "relay-only", "online_hosts": len(manager.hosts)}


@app.get("/api/devices")
async def devices():
    return {"devices": [
        {"device_id": sid, "busy": s.peer is not None}
        for sid, s in manager.hosts.items()
    ]}


async def _serve(ws: WebSocket, is_host: bool):
    """统一连接循环：信令本地处理，业务消息透明转发"""
    # 可选访问口令校验：配置了 token 时，客户端须在 URL 带 ?token=xxx
    if ACCESS_TOKEN:
        supplied = ws.query_params.get("token", "")
        if supplied != ACCESS_TOKEN:
            await ws.close(code=4401, reason="invalid token")
            return
    await ws.accept()
    if is_host:
        session = await manager.register_host(ws)
        await ws.send_text(to_json(make_msg(
            MSG_REGISTERED, device_id=session.device_id, password=session.password,
            message="注册成功，请将设备 ID 和密码告知控制方",
        )))
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = from_json(raw)
                t = msg.get("type")
            except Exception:
                continue

            if t not in SERVER_MESSAGES:
                # 业务消息（screen/input/file_*）→ 纯透传
                await manager.relay_raw(ws, raw)
                continue

            if is_host:
                if t == MSG_ACCEPT:
                    await manager.handle_accept(ws, msg.get("request_id"))
                elif t == MSG_REJECT:
                    await manager.handle_reject(ws, msg.get("request_id"))
                elif t == MSG_DISCONNECT:
                    break
            else:
                if t == MSG_CONNECT_REQUEST:
                    await manager.handle_connect_request(
                        ws, msg.get("device_id"), msg.get("password")
                    )
                elif t == MSG_DISCONNECT:
                    break
            # MSG_HEARTBEAT 等：无需处理
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        await manager.disconnect_peer(ws)
        if is_host:
            await manager.unregister_host(ws)


@app.websocket("/ws/host")
async def host_endpoint(ws: WebSocket):
    await _serve(ws, is_host=True)


@app.websocket("/ws/controller")
async def controller_endpoint(ws: WebSocket):
    await _serve(ws, is_host=False)


if __name__ == "__main__":
    # 打包为 exe 后直接运行入口；配置见 config.json 或环境变量
    import uvicorn
    print(f"RemoteDesk Relay 启动于 {CONFIG['host']}:{CONFIG['port']} "
          f"(token={'已设置' if ACCESS_TOKEN else '未设置，仅限可信网络'})", flush=True)
    uvicorn.run(app, host=CONFIG["host"], port=CONFIG["port"],
                log_level="info", ws_max_size=8 * 1024 * 1024)
