"""
远程桌面通道 - 统一消息协议（JSON over WebSocket）

设计原则：
  服务端为「纯通道」，只解析握手/信令类消息，其余消息一律透明转发，
  因此屏幕、输入、文件传输等业务对服务端完全无感知，保持轻量。

所有消息均为 JSON: {"type": "...", "ts": <毫秒>, ...字段}
"""

import json
import time
from typing import Any, Dict

PROTOCOL_VERSION = "1.0"

# ---------- 握手 / 信令（服务端会解析） ----------
MSG_REGISTER = "register"                    # 被控端 -> 服务端：请求注册
MSG_REGISTERED = "registered"                # 服务端 -> 被控端：分配 ID/密码
MSG_CONNECT_REQUEST = "connect_request"      # 主控端 -> 服务端：请求连接
MSG_INCOMING = "incoming"                    # 服务端 -> 被控端：收到连接请求
MSG_ACCEPT = "accept"                        # 被控端 -> 服务端：同意
MSG_REJECT = "reject"                        # 被控端 -> 服务端：拒绝
MSG_CONNECTED = "connected"                  # 服务端 -> 双方：连接建立
MSG_PEER_DISCONNECTED = "peer_disconnected"  # 服务端 -> 一方：对端掉线
MSG_ERROR = "error"                          # 服务端 -> 客户端：错误
MSG_DISCONNECT = "disconnect"                # 任一方 -> 服务端：主动断开
MSG_HEARTBEAT = "heartbeat"                  # 双向心跳

# ---------- 业务消息（服务端透明转发，不解析内容） ----------
MSG_SCREEN = "screen"                        # 被控端 -> 主控端：屏幕帧(base64 JPEG)
MSG_INPUT = "input"                          # 主控端 -> 被控端：输入事件

# 文件传输
MSG_FILE_OFFER = "file_offer"                # 发起方 -> 接收方：声明文件 {id,name,size,sha256,chunks}
MSG_FILE_ACCEPT = "file_accept"              # 接收方 -> 发起方：同意/拒绝 {id,accepted}
MSG_FILE_CHUNK = "file_chunk"               # 发起方 -> 接收方：分片 {id,seq,data}
MSG_FILE_END = "file_end"                   # 发起方 -> 接收方：发送完成 {id}
MSG_FILE_PROGRESS = "file_progress"         # 接收方 -> 发起方：进度 {id,received}
MSG_FILE_CANCEL = "file_cancel"             # 任一方 -> 对方：取消 {id,reason}
MSG_FILE_REQUEST = "file_request"           # 主控端 -> 被控端：请求被控端发来某文件 {path}

# 服务端解析集合（其余一律透传）
SERVER_MESSAGES = {
    MSG_REGISTER, MSG_REGISTERED, MSG_CONNECT_REQUEST, MSG_INCOMING,
    MSG_ACCEPT, MSG_REJECT, MSG_CONNECTED, MSG_PEER_DISCONNECTED,
    MSG_ERROR, MSG_DISCONNECT, MSG_HEARTBEAT,
}

# ---------- 输入子类型 ----------
INPUT_MOUSE_MOVE = "mouse_move"
INPUT_MOUSE_CLICK = "mouse_click"
INPUT_MOUSE_SCROLL = "mouse_scroll"
INPUT_KEY_DOWN = "key_down"
INPUT_KEY_UP = "key_up"

MOUSE_LEFT = "left"
MOUSE_RIGHT = "right"
MOUSE_MIDDLE = "middle"

# ---------- 文件传输常量 ----------
CHUNK_SIZE = 64 * 1024   # 每片原始字节数（base64 后约 87KB）


def make_msg(msg_type: str, **kwargs) -> Dict[str, Any]:
    data: Dict[str, Any] = {"type": msg_type, "ts": int(time.time() * 1000)}
    data.update(kwargs)
    return data


def to_json(msg: Dict[str, Any]) -> str:
    return json.dumps(msg, ensure_ascii=False, separators=(",", ":"))


def from_json(raw: str) -> Dict[str, Any]:
    return json.loads(raw)
