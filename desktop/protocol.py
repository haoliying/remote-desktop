"""远程桌面通道 - 统一消息协议（与 server/protocol.py 保持一致）。"""

import json
import time
from typing import Any, Dict

PROTOCOL_VERSION = "1.0"

MSG_REGISTER = "register"
MSG_REGISTERED = "registered"
MSG_CONNECT_REQUEST = "connect_request"
MSG_INCOMING = "incoming"
MSG_ACCEPT = "accept"
MSG_REJECT = "reject"
MSG_CONNECTED = "connected"
MSG_PEER_DISCONNECTED = "peer_disconnected"
MSG_SCREEN = "screen"
MSG_INPUT = "input"
MSG_HEARTBEAT = "heartbeat"
MSG_ERROR = "error"
MSG_DISCONNECT = "disconnect"

MSG_FILE_OFFER = "file_offer"
MSG_FILE_ACCEPT = "file_accept"
MSG_FILE_CHUNK = "file_chunk"
MSG_FILE_END = "file_end"
MSG_FILE_PROGRESS = "file_progress"
MSG_FILE_CANCEL = "file_cancel"
MSG_FILE_REQUEST = "file_request"

INPUT_MOUSE_MOVE = "mouse_move"
INPUT_MOUSE_CLICK = "mouse_click"
INPUT_MOUSE_SCROLL = "mouse_scroll"
INPUT_KEY_DOWN = "key_down"
INPUT_KEY_UP = "key_up"

MOUSE_LEFT = "left"
MOUSE_RIGHT = "right"
MOUSE_MIDDLE = "middle"

CHUNK_SIZE = 64 * 1024


def make_msg(msg_type: str, **kwargs) -> Dict[str, Any]:
    data: Dict[str, Any] = {"type": msg_type, "ts": int(time.time() * 1000)}
    data.update(kwargs)
    return data


def to_json(msg: Dict[str, Any]) -> str:
    return json.dumps(msg, ensure_ascii=False, separators=(",", ":"))


def from_json(raw: str) -> Dict[str, Any]:
    return json.loads(raw)
