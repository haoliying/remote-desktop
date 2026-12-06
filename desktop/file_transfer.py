"""
文件传输模块（电脑端）

支持：
  - 分片传输（每片 64KB，base64 编码后走 WebSocket 通道）
  - SHA-256 完整性校验
  - 接收方确认后才发送
  - 取消传输
  - 文件名安全化处理（防目录穿越）
  - 进度回调

协议时序：
  发送方: file_offer -> [等待 file_accept] -> file_chunk*N -> file_end
  接收方: file_accept -> file_chunk*N -> file_end(校验) -> success
"""

import base64
import hashlib
import os
import re
import uuid
from typing import Callable, Dict, Optional

from protocol import (
    CHUNK_SIZE, MSG_FILE_OFFER, MSG_FILE_ACCEPT, MSG_FILE_CHUNK,
    MSG_FILE_END, MSG_FILE_PROGRESS, MSG_FILE_CANCEL, make_msg,
)


def safe_filename(name: str) -> str:
    """清理文件名，防止路径穿越与非法字符"""
    name = os.path.basename(str(name)).replace("\\", "/")
    name = os.path.basename(name)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name or "unnamed"


def new_transfer_id() -> str:
    return uuid.uuid4().hex


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class FileSender:
    """发起方：把本地文件分片发送出去"""

    def __init__(self, send_fn: Callable[[dict], None]):
        self._send = send_fn           # 发送 JSON 消息的回调
        self.active: Dict[str, dict] = {}   # id -> {path, chunks, ...}

    def offer(self, path: str, name: Optional[str] = None) -> str:
        """声明一个待发送文件，返回 transfer_id。等待对方 file_accept 后发送。"""
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        tid = new_transfer_id()
        size = os.path.getsize(path)
        digest = sha256_file(path)
        fname = safe_filename(name or os.path.basename(path))
        chunks = max(1, (size + CHUNK_SIZE - 1) // CHUNK_SIZE)
        self.active[tid] = {
            "path": path, "name": fname, "size": size,
            "sha256": digest, "chunks": chunks, "sent": 0,
        }
        self._send(make_msg(
            MSG_FILE_OFFER, id=tid, name=fname, size=size,
            sha256=digest, chunks=chunks,
        ))
        return tid

    def on_accept(self, tid: str, accepted: bool):
        """收到接收方确认，开始发送分片"""
        info = self.active.get(tid)
        if not info:
            return
        if not accepted:
            self.active.pop(tid, None)
            return
        with open(info["path"], "rb") as f:
            seq = 0
            while True:
                block = f.read(CHUNK_SIZE)
                if not block:
                    break
                self._send(make_msg(
                    MSG_FILE_CHUNK, id=tid, seq=seq,
                    data=base64.b64encode(block).decode("ascii"),
                ))
                seq += 1
                info["sent"] = seq
        self._send(make_msg(MSG_FILE_END, id=tid))
        self.active.pop(tid, None)

    def cancel(self, tid: str, reason: str = "发送方取消"):
        if tid in self.active:
            self.active.pop(tid, None)
            self._send(make_msg(MSG_FILE_CANCEL, id=tid, reason=reason))


class FileReceiver:
    """接收方：接收分片、落盘、校验"""

    def __init__(self, save_dir: str, send_fn: Callable[[dict], None],
                 on_progress: Optional[Callable[[str, int, int], None]] = None,
                 on_done: Optional[Callable[[str, str, bool, str], None]] = None):
        self.save_dir = save_dir
        self._send = send_fn
        self._on_progress = on_progress
        self._on_done = on_done
        self.incoming: Dict[str, dict] = {}
        os.makedirs(save_dir, exist_ok=True)

    def on_offer(self, msg: dict, auto_accept: bool = True):
        """收到文件声明。auto_accept=True 时自动同意（电脑被控端默认策略）。"""
        tid = msg.get("id")
        info = {
            "id": tid, "name": safe_filename(msg.get("name", "unnamed")),
            "size": int(msg.get("size", 0)), "sha256": msg.get("sha256", ""),
            "chunks": int(msg.get("chunks", 0)), "received": 0,
            "parts": {}, "path": None,
        }
        self.incoming[tid] = info
        self._send(make_msg(MSG_FILE_ACCEPT, id=tid, accepted=True))
        return info

    def on_chunk(self, msg: dict):
        tid = msg.get("id")
        info = self.incoming.get(tid)
        if not info:
            return
        seq = int(msg.get("seq", 0))
        info["parts"][seq] = base64.b64decode(msg.get("data", ""))
        info["received"] = len(info["parts"])
        if self._on_progress:
            self._on_progress(tid, info["received"], info["chunks"])
        # 每 10 片回传一次进度
        if info["received"] % 10 == 0:
            self._send(make_msg(MSG_FILE_PROGRESS, id=tid, received=info["received"]))

    def on_end(self, tid: str):
        info = self.incoming.get(tid)
        if not info:
            return
        ok = False
        detail = ""
        try:
            expected = info["chunks"]
            missing = [i for i in range(expected) if i not in info["parts"]]
            if missing:
                detail = f"缺少分片: {missing[:5]}"
            else:
                target = os.path.join(self.save_dir, info["name"])
                # 避免覆盖：追加序号
                base, ext = os.path.splitext(info["name"])
                idx = 1
                while os.path.exists(target):
                    target = os.path.join(self.save_dir, f"{base}_{idx}{ext}")
                    idx += 1
                with open(target, "wb") as f:
                    for i in range(expected):
                        f.write(info["parts"][i])
                actual = sha256_file(target)
                if actual == info["sha256"]:
                    ok = True
                    detail = target
                else:
                    detail = f"校验失败，已删除。期望 {info['sha256']} 实际 {actual}"
                    os.remove(target)
        except Exception as e:
            detail = f"写入失败: {e}"
        finally:
            self.incoming.pop(tid, None)
            if self._on_done:
                self._on_done(tid, info["name"], ok, detail)
            self._send(make_msg(MSG_FILE_PROGRESS, id=tid, received=info["chunks"] if ok else -1))

    def on_cancel(self, tid: str, reason: str = ""):
        self.incoming.pop(tid, None)
        if self._on_done:
            self._on_done(tid, "", False, f"已取消: {reason}")
