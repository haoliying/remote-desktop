"""
远程桌面控制系统 - 电脑被控端（Windows / Linux）

安全特性：
  - 连接必须由本机用户弹窗明确确认，绝不静默连接
  - 无图形环境默认拒绝连接（安全优先）
  - 文件接收落到独立目录，带 SHA-256 校验，路径安全化

用法：
  python host.py --server ws://服务器:8000 --download-dir ./received
  python host.py --send-file /path/to/file.pdf   # 连接后主动发送文件给控制方
"""

import argparse
import asyncio
import os

import websockets

from protocol import (
    MSG_REGISTERED, MSG_INCOMING, MSG_ACCEPT, MSG_REJECT, MSG_CONNECTED,
    MSG_PEER_DISCONNECTED, MSG_SCREEN, MSG_INPUT, MSG_ERROR,
    MSG_FILE_OFFER, MSG_FILE_ACCEPT, MSG_FILE_CHUNK, MSG_FILE_END,
    MSG_FILE_PROGRESS, MSG_FILE_CANCEL, MSG_FILE_REQUEST,
    make_msg, to_json, from_json,
)
from screen import capture_screen
from input_ctl import execute_input
from file_transfer import FileSender, FileReceiver


class HostClient:
    def __init__(self, server_url: str, download_dir: str, fps: int = 10,
                 quality: int = 45, token: str = ""):
        self.server_url = server_url.rstrip("/")
        self.token = token.strip()
        self.download_dir = os.path.abspath(download_dir)
        self.fps = fps
        self.quality = quality
        self.ws = None
        self.connected = False
        self.running = True
        self.screen_task = None
        self.pending_send = None   # 连接建立后要发送的文件路径

        def send_json(obj):
            if self.ws:
                asyncio.create_task(self.ws.send(to_json(obj)))
        self.sender = FileSender(send_json)
        self.receiver = FileReceiver(
            self.download_dir, send_json,
            on_progress=self._on_file_progress,
            on_done=self._on_file_done,
        )

    def log(self, msg: str):
        print(f"[被控端] {msg}", flush=True)

    def _on_file_progress(self, tid, received, total):
        if total > 0:
            self.log(f"接收文件 {tid[:8]} 进度: {received}/{total} 片")

    def _on_file_done(self, tid, name, ok, detail):
        if ok:
            self.log(f"文件接收成功: {name} -> {detail}")
        else:
            self.log(f"文件接收失败: {name or tid[:8]} ({detail})")

    def ask_confirmation(self, ip: str) -> bool:
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            result = messagebox.askyesno(
                "远程控制请求",
                f"来自 {ip} 的用户请求远程控制您的设备。\n\n"
                "如确为信任的人，请点击「是」允许；否则点击「否」拒绝。\n\n"
                "连接后对方可查看屏幕、操作鼠标键盘，并可向您传输文件。",
            )
            root.destroy()
            return bool(result)
        except Exception as e:
            self.log(f"无法弹出确认窗口（{e}），出于安全考虑拒绝连接")
            return False

    async def handle_message(self, msg: dict):
        t = msg.get("type")

        if t == MSG_REGISTERED:
            self.log("=" * 52)
            self.log(f"设备 ID : {msg.get('device_id')}")
            self.log(f"临时密码: {msg.get('password')}")
            self.log("请将以上信息告知控制方，切勿泄露给陌生人")
            self.log("=" * 52)

        elif t == MSG_INCOMING:
            self.log(f"收到连接请求：{msg.get('message', '')}")
            approved = await asyncio.to_thread(
                self.ask_confirmation, msg.get("controller_ip", "unknown")
            )
            if approved:
                await self.ws.send(to_json(make_msg(MSG_ACCEPT, request_id=msg.get("request_id"))))
                self.log("您已同意连接，正在建立通道…")
            else:
                await self.ws.send(to_json(make_msg(MSG_REJECT, request_id=msg.get("request_id"))))
                self.log("您已拒绝连接")

        elif t == MSG_CONNECTED:
            self.connected = True
            self.log("远程控制连接已建立。按 Ctrl+C 可退出程序。")
            if not self.screen_task or self.screen_task.done():
                self.screen_task = asyncio.create_task(self.screen_loop())
            if self.pending_send:
                path = self.pending_send
                self.pending_send = None
                if os.path.isfile(path):
                    tid = self.sender.offer(path)
                    self.log(f"主动发送文件: {os.path.basename(path)} (id={tid[:8]})")

        elif t == MSG_PEER_DISCONNECTED:
            self.connected = False
            self.log("控制方已断开连接，等待新的连接请求…")

        elif t == MSG_INPUT:
            await asyncio.to_thread(execute_input, msg)

        elif t == MSG_FILE_OFFER:
            self.log(f"对方发来文件: {msg.get('name')} ({msg.get('size')} 字节)")
            self.receiver.on_offer(msg, auto_accept=True)

        elif t == MSG_FILE_CHUNK:
            self.receiver.on_chunk(msg)

        elif t == MSG_FILE_END:
            self.receiver.on_end(msg.get("id"))

        elif t == MSG_FILE_CANCEL:
            self.receiver.on_cancel(msg.get("id"), msg.get("reason", ""))

        elif t == MSG_FILE_REQUEST:
            path = msg.get("path", "")
            # 仅允许发送 download_dir 之外的明确路径需谨慎；这里按用户启动参数策略
            if path and os.path.isfile(path):
                tid = self.sender.offer(path)
                self.log(f"应控制方请求发送文件: {path} (id={tid[:8]})")
            else:
                self.log(f"控制方请求的文件不存在: {path}")

        elif t == MSG_FILE_ACCEPT:
            self.sender.on_accept(msg.get("id"), bool(msg.get("accepted")))

        elif t == MSG_FILE_PROGRESS:
            if msg.get("received") == -1:
                self.log("对方文件校验失败")

        elif t == MSG_ERROR:
            self.log(f"服务端提示：{msg.get('reason', '')}")

    async def screen_loop(self):
        interval = 1.0 / max(1, self.fps)
        while self.connected and self.running:
            try:
                data, dw, dh, ow, oh = await asyncio.to_thread(capture_screen, self.quality)
                await self.ws.send(to_json(make_msg(
                    MSG_SCREEN, data=data, width=dw, height=dh,
                    screen_width=ow, screen_height=oh,
                )))
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.log(f"屏幕捕获失败：{e}")
                break

    async def run(self):
        url = f"{self.server_url}/ws/host"
        if self.token:
            from urllib.parse import urlencode
            url += "?" + urlencode({"token": self.token})
        while self.running:
            try:
                async with websockets.connect(url, max_size=None) as ws:
                    self.ws = ws
                    self.connected = False
                    self.log(f"已连接到服务端 {url}；文件保存到 {self.download_dir}")
                    while self.running:
                        raw = await ws.recv()
                        await self.handle_message(from_json(raw))
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.log(f"连接中断：{e}，5 秒后自动重连…")
                await asyncio.sleep(5)

    def stop(self):
        self.running = False
        self.connected = False


def main():
    parser = argparse.ArgumentParser(description="远程桌面控制系统 - 电脑被控端")
    parser.add_argument("--server", default="ws://localhost:8000", help="服务端 WebSocket 地址")
    parser.add_argument("--download-dir", default="./received", help="接收文件保存目录")
    parser.add_argument("--fps", type=int, default=10, help="屏幕帧率")
    parser.add_argument("--quality", type=int, default=45, help="JPEG 质量 1-100")
    parser.add_argument("--send-file", default=None, help="连接建立后主动发送的文件路径")
    parser.add_argument("--token", default="", help="服务端访问口令（服务端配置 token 时必填）")
    args = parser.parse_args()

    client = HostClient(args.server, args.download_dir, args.fps, args.quality, args.token)
    client.pending_send = args.send_file
    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        client.stop()
        print("\n[被控端] 已安全退出")


if __name__ == "__main__":
    main()
