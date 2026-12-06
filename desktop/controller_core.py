"""
主控端核心逻辑（与 GUI 解耦，便于测试）

职责：
  - 以「主控端」身份连接通道服务端
  - 填写设备 ID + 验证码发起连接
  - 接收屏幕帧、发送输入事件
  - 双向文件传输

不依赖任何 GUI 库：所有事件通过回调抛出，GUI 层自行渲染。
"""

import asyncio
import threading
from typing import Callable, Optional

import websockets

from protocol import (
    MSG_CONNECT_REQUEST, MSG_CONNECTED, MSG_REJECT, MSG_PEER_DISCONNECTED,
    MSG_SCREEN, MSG_INPUT, MSG_ERROR, MSG_DISCONNECT, MSG_HEARTBEAT,
    MSG_FILE_OFFER, MSG_FILE_ACCEPT, MSG_FILE_CHUNK, MSG_FILE_END,
    MSG_FILE_PROGRESS, MSG_FILE_CANCEL,
    make_msg, to_json, from_json,
)
from file_transfer import FileSender, FileReceiver


class ControllerCore:
    def __init__(self, server_url: str, device_id: str, password: str,
                 on_event: Callable[[dict], None],
                 on_state: Callable[[str], None], token: str = ""):
        self.server_url = server_url.rstrip("/")
        self.token = token.strip()
        self.device_id = device_id.strip()
        self.password = password.strip()
        self.on_event = on_event
        self.on_state = on_state

        self._ws = None
        self._loop = None
        self._thread = None
        self.connected = False
        self.running = False

        # 文件传输：send_fn 线程安全地经 websocket 发送
        self.sender = FileSender(self.send)
        self.receiver = FileReceiver(
            save_dir="received",
            send_fn=self.send,
            on_progress=lambda tid, r, t: self._emit("file_progress_local",
                                                      id=tid, received=r, total=t),
            on_done=lambda tid, name, ok, detail: self._emit(
                "file_done", id=tid, name=name, ok=ok, detail=detail),
        )

    def _emit(self, etype: str, **kw):
        self.on_event(make_msg(etype, **kw))

    def start(self):
        """在后台线程启动事件循环"""
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._connect_and_serve())

    async def _connect_and_serve(self):
        url = self.server_url + "/ws/controller"
        if self.token:
            from urllib.parse import urlencode
            url += "?" + urlencode({"token": self.token})
        while self.running:
            try:
                async with websockets.connect(url, max_size=None) as ws:
                    self._ws = ws
                    self.on_state("已连接服务端，正在验证验证码…")
                    await ws.send(to_json(make_msg(
                        MSG_CONNECT_REQUEST,
                        device_id=self.device_id, password=self.password,
                    )))
                    async for raw in ws:
                        if not self.running:
                            break
                        try:
                            msg = from_json(raw)
                        except Exception:
                            continue
                        self._dispatch(msg)
            except asyncio.CancelledError:
                break
            except Exception as e:
                if self.running:
                    self.on_state(f"连接失败/中断：{e}，5 秒后重连…")
                    await asyncio.sleep(5)
            finally:
                self._ws = None
                if self.connected:
                    self.connected = False
                    self.on_event(make_msg(MSG_PEER_DISCONNECTED))

    def _dispatch(self, msg: dict):
        t = msg.get("type")
        if t == MSG_CONNECTED:
            self.connected = True
            self.on_state("连接成功，正在接收远程画面…")
            self.on_event(msg)
        elif t in (MSG_REJECT, MSG_ERROR):
            self.on_event(msg)
        elif t == MSG_PEER_DISCONNECTED:
            self.connected = False
            self.on_state("对方已断开连接")
            self.on_event(msg)
        elif t == MSG_SCREEN:
            self.on_event(msg)
        elif t in (MSG_FILE_OFFER, MSG_FILE_CHUNK, MSG_FILE_END,
                   MSG_FILE_CANCEL, MSG_FILE_ACCEPT, MSG_FILE_PROGRESS):
            # 文件传输协议由 FileSender/FileReceiver 处理
            if t == MSG_FILE_OFFER:
                self.receiver.on_offer(msg, auto_accept=True)
            elif t == MSG_FILE_CHUNK:
                self.receiver.on_chunk(msg)
            elif t == MSG_FILE_END:
                self.receiver.on_end(msg.get("id"))
            elif t == MSG_FILE_CANCEL:
                self.receiver.on_cancel(msg.get("id"), msg.get("reason", ""))
            elif t == MSG_FILE_ACCEPT:
                self.sender.on_accept(msg.get("id"), bool(msg.get("accepted")))
            self.on_event(msg)

    def send(self, obj: dict):
        """线程安全发送：从任意线程调用"""
        if self._ws and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._ws.send(to_json(obj)), self._loop
            )

    # ---------- 对外操作 ----------
    def send_input(self, action: str, **kw):
        self.send(make_msg(MSG_INPUT, action=action, **kw))

    def send_file(self, path: str) -> str:
        return self.sender.offer(path)

    def stop(self):
        self.running = False
        ws, loop = self._ws, self._loop
        if ws and loop and loop.is_running():
            # 主动关闭连接，让 async for 结束、循环自然退出，避免强制 stop 抛异常
            async def _close():
                try:
                    await ws.send(to_json(make_msg(MSG_DISCONNECT)))
                except Exception:
                    pass
                await ws.close()
            try:
                asyncio.run_coroutine_threadsafe(_close(), loop)
            except Exception:
                pass
