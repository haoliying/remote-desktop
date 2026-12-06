"""
远程桌面控制系统 - 主控端客户端（Windows / Linux 桌面）

独立 GUI 程序，不依赖浏览器：
  - 填写服务端地址、被控端设备 ID、验证码
  - 实时查看被控端屏幕
  - 操作被控端鼠标键盘
  - 双向文件传输（拖拽/选择文件发送，接收文件落盘）

用法：
  python controller.py
  python controller.py --server ws://公网IP:8000 --device-id 123456789 --password abc123
"""

import argparse
import base64
import io
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from controller_core import ControllerCore
from protocol import (
    MSG_CONNECTED, MSG_REJECT, MSG_ERROR, MSG_PEER_DISCONNECTED, MSG_SCREEN,
)


class ControllerGUI:
    def __init__(self, root: tk.Tk, server="ws://localhost:8000",
                 device_id="", password="", token=""):
        self.root = root
        self.root.title("RemoteDesk 主控端")
        self.root.geometry("1100x760")
        self.core = None
        self.events = queue.Queue()
        self.photo = None
        self.screen_w = 0
        self.screen_h = 0
        self.img_scale = 1.0

        self._build_ui(server, device_id, password, token)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(80, self._pump)

    def _build_ui(self, server, device_id, password, token=""):
        top = ttk.Frame(self.root, padding=8)
        top.pack(side="top", fill="x")

        ttk.Label(top, text="服务端:").grid(row=0, column=0, sticky="e", padx=4, pady=4)
        self.server_var = tk.StringVar(value=server)
        ttk.Entry(top, textvariable=self.server_var, width=30).grid(row=0, column=1, sticky="w", padx=4)

        ttk.Label(top, text="设备 ID:").grid(row=0, column=2, sticky="e", padx=4)
        self.dev_var = tk.StringVar(value=device_id)
        ttk.Entry(top, textvariable=self.dev_var, width=14).grid(row=0, column=3, sticky="w", padx=4)

        ttk.Label(top, text="验证码:").grid(row=0, column=4, sticky="e", padx=4)
        self.pwd_var = tk.StringVar(value=password)
        ttk.Entry(top, textvariable=self.pwd_var, width=10, show="*").grid(row=0, column=5, sticky="w", padx=4)

        self.connect_btn = ttk.Button(top, text="连接", command=self.on_connect)
        self.connect_btn.grid(row=0, column=6, padx=6)
        self.disconnect_btn = ttk.Button(top, text="断开", command=self.on_disconnect, state="disabled")
        self.disconnect_btn.grid(row=0, column=7, padx=4)

        ttk.Label(top, text="访问口令:").grid(row=1, column=0, sticky="e", padx=4, pady=2)
        self.token_var = tk.StringVar(value=token)
        ttk.Entry(top, textvariable=self.token_var, width=30, show="*").grid(
            row=1, column=1, columnspan=2, sticky="w", padx=4)
        ttk.Label(top, text="(服务端未设置口令可留空)", foreground="#999").grid(
            row=1, column=3, columnspan=4, sticky="w")

        self.status = tk.StringVar(value="未连接")
        ttk.Label(self.root, textvariable=self.status, foreground="#0a6", padding=(8, 2)).pack(
            side="top", fill="x")

        # 屏幕显示区
        mid = ttk.Frame(self.root)
        mid.pack(side="top", fill="both", expand=True)
        self.canvas = tk.Canvas(mid, bg="#0b0c0f", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.focus_set()

        self.canvas.bind("<Motion>", self.on_mouse_move)
        self.canvas.bind("<ButtonPress-1>", lambda e: self.on_mouse_click(e, True))
        self.canvas.bind("<ButtonRelease-1>", lambda e: self.on_mouse_click(e, False))
        self.canvas.bind("<ButtonPress-3>", lambda e: self.on_mouse_click(e, True, "right"))
        self.canvas.bind("<ButtonRelease-3>", lambda e: self.on_mouse_click(e, False, "right"))
        self.canvas.bind("<MouseWheel>", self.on_scroll)
        self.canvas.bind("<KeyPress>", self.on_key_down)
        self.canvas.bind("<KeyRelease>", self.on_key_up)
        self.canvas.bind("<Button-1>", lambda e: self.canvas.focus_set(), add="+")

        # 底部工具栏
        bottom = ttk.Frame(self.root, padding=8)
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="发送文件到被控端", command=self.on_send_file).pack(side="left", padx=4)
        ttk.Label(bottom, text="接收目录: received/").pack(side="left", padx=10)
        self.log = tk.StringVar(value="就绪")
        ttk.Label(bottom, textvariable=self.log, foreground="#666").pack(side="right")

    # ---------- 事件队列 ----------
    def _push(self, msg):
        self.events.put(msg)

    def _pump(self):
        try:
            while True:
                msg = self.events.get_nowait()
                self._handle(msg)
        except queue.Empty:
            pass
        self.root.after(80, self._pump)

    def _handle(self, msg):
        t = msg.get("type")
        if t == MSG_CONNECTED:
            self.status.set("已连接 · 正在接收画面")
            self.connect_btn.config(state="disabled")
            self.disconnect_btn.config(state="normal")
        elif t in (MSG_REJECT, MSG_ERROR):
            reason = msg.get("reason", "")
            if t == MSG_REJECT:
                reason = reason or "对方拒绝了连接"
            self.status.set("连接失败: " + reason)
            messagebox.showwarning("连接失败", reason)
        elif t == MSG_PEER_DISCONNECTED:
            self.status.set("对方已断开连接")
            self.connect_btn.config(state="normal")
            self.disconnect_btn.config(state="disabled")
            self.canvas.delete("all")
        elif t == MSG_SCREEN:
            self._render_screen(msg)
        elif t == "file_done":
            ok = msg.get("ok")
            name = msg.get("name", "")
            if ok:
                self.log.set(f"文件已接收: {name}")
            else:
                self.log.set(f"文件传输失败: {msg.get('detail', '')[:40]}")
        elif t == "file_progress_local":
            self.log.set(f"发送进度 {msg.get('received')}/{msg.get('total')}")

    def _render_screen(self, msg):
        try:
            data = base64.b64decode(msg["data"])
            img = Image.open(io.BytesIO(data)).convert("RGB")
            self.screen_w = int(msg.get("screen_width", img.width))
            self.screen_h = int(msg.get("screen_height", img.height))
            cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
            if cw < 10 or ch < 10:
                return
            scale = min(cw / img.width, ch / img.height)
            disp = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
            self.img_scale = scale
            self.photo = ImageTk.PhotoImage(disp)
            self.canvas.delete("all")
            ox = (cw - disp.width) // 2
            oy = (ch - disp.height) // 2
            self._offset = (ox, oy)
            self.canvas.create_image(ox, oy, anchor="nw", image=self.photo)
        except Exception:
            pass

    def _to_remote(self, event):
        # 画布坐标 -> 远程原始屏幕坐标
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if not hasattr(self, "_offset"):
            self._offset = (0, 0)
        ox, oy = self._offset
        x = (event.x - ox) / self.img_scale
        y = (event.y - oy) / self.img_scale
        x = max(0, min(self.screen_w, int(x)))
        y = max(0, min(self.screen_h, int(y)))
        return x, y

    # ---------- 鼠标键盘 ----------
    def on_mouse_move(self, event):
        if self.core and self.core.connected:
            x, y = self._to_remote(event)
            self.core.send_input("mouse_move", x=x, y=y)

    def on_mouse_click(self, event, down, button="left"):
        if self.core and self.core.connected:
            x, y = self._to_remote(event)
            self.core.send_input("mouse_move", x=x, y=y)
            self.core.send_input("mouse_click", button=button, down=down)

    def on_scroll(self, event):
        if self.core and self.core.connected:
            self.core.send_input("mouse_scroll", dx=0, dy=-1 if event.delta > 0 else 1)

    def on_key_down(self, event):
        if self.core and self.core.connected:
            self.core.send_input("key_down", key=event.keysym)

    def on_key_up(self, event):
        if self.core and self.core.connected:
            self.core.send_input("key_up", key=event.keysym)

    # ---------- 按钮 ----------
    def on_connect(self):
        server = self.server_var.get().strip()
        dev = self.dev_var.get().strip()
        pwd = self.pwd_var.get().strip()
        if not dev.isdigit() or len(dev) != 9:
            messagebox.showwarning("输入错误", "请输入 9 位设备 ID")
            return
        if not pwd:
            messagebox.showwarning("输入错误", "请输入验证码")
            return
        self.status.set("正在连接…")
        self.core = ControllerCore(
            server, dev, pwd,
            on_event=self._push,
            on_state=lambda s: self.status.set(s),
            token=self.token_var.get().strip(),
        )
        self.core.start()

    def on_disconnect(self):
        if self.core:
            self.core.stop()
            self.core = None
        self.status.set("已断开")
        self.connect_btn.config(state="normal")
        self.disconnect_btn.config(state="disabled")
        self.canvas.delete("all")

    def on_send_file(self):
        if not self.core or not self.core.connected:
            messagebox.showinfo("提示", "请先连接被控端")
            return
        path = filedialog.askopenfilename(title="选择要发送的文件")
        if path:
            self.core.send_file(path)
            self.log.set(f"正在发送: {os.path.basename(path)}")

    def on_close(self):
        if self.core:
            self.core.stop()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="RemoteDesk 主控端客户端")
    parser.add_argument("--server", default="ws://localhost:8000")
    parser.add_argument("--device-id", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--token", default="", help="服务端访问口令")
    args = parser.parse_args()

    root = tk.Tk()
    ControllerGUI(root, args.server, args.device_id, args.password, args.token)
    root.mainloop()


if __name__ == "__main__":
    main()
