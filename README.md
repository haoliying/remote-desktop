# RemoteDesk 远程桌面控制系统

一个类似向日葵 / ToDesk / TeamViewer 的**远程协助**程序：轻量通道服务端 + 电脑被控端 + Android 被控端 + 浏览器主控端，支持**双向文件传输**。可一键构建多平台产物并发布到 GitHub Releases。

> **重要声明**：本项目仅用于**合法授权**的远程协助、个人设备远程管理等场景。所有连接必须由被控端用户手动确认，程序不含任何静默安装、隐蔽运行或绕过授权的功能。请勿用于未经他人同意的访问。

## 一、架构：服务端只是通道

服务端被刻意设计为**轻量纯通道（relay-only）**：

- 只解析握手/信令消息（注册、连接请求、授权确认、心跳）。
- 屏幕帧、输入事件、**文件传输**等所有业务消息一律**透明转发**——服务端不解析结构、不落盘、不缓存。
- 因此文件传输对服务端零改动、零存储，内存占用与传输内容无关。

```
电脑被控端 ┐                                ┌─ 浏览器主控端（屏幕/键鼠/文件）
           ├─ ws/host ──> [ 通道服务端 ] <── ws/controller ──┤
Android端  ┘              (仅转发/不存储)                    └─ 双向文件传输
```

| 组件 | 目录 | 技术 | 产物 |
|------|------|------|------|
| 通道服务端 | `server/` | FastAPI + WebSocket | `remotedesk-server.exe`（Win）/ 二进制（Linux）/ tar |
| 电脑被控端 | `desktop/` | Python + mss + pynput | `remotedesk-host.exe`（Win）/ 二进制（Linux） |
| Android 被控端 | `android/` | Kotlin + OkHttp + MediaProjection | `remotedesk-host.apk` |
| 主控端 | `web/` | 内联单页 HTML/JS | 由服务端托管 |

## 二、功能

- 屏幕查看（电脑 / Android MediaProjection）
- 远程鼠标键盘控制（电脑端 pynput；Android 端无障碍点击/手势）
- **双向文件传输**：分片（64KB）、SHA-256 校验、进度显示、取消、文件名安全化
- 连接必须被控端用户**手动确认**；无图形环境默认拒绝

## 三、文件传输协议（经服务端透明转发）

```
发送方: file_offer{id,name,size,sha256,chunks}
        ← file_accept{id,accepted}
        file_chunk{id,seq,data(base64)} × N
        file_end{id}
接收方: file_progress{id,received}（每 10 片回传）
        收齐后校验 SHA-256，一致才落盘
```

- 主控 → 被控：网页选文件，分片上传，被控端落到 `--download-dir`（电脑）或 `received/`（Android）。
- 被控 → 主控：被控端 `--send-file` 主动发送，主控端浏览器自动下载。

## 四、本地运行

```bash
cd remote-desktop
pip3 install -r requirements.txt

# 1) 启动通道服务端
cd server && uvicorn main:app --host 0.0.0.0 --port 8000

# 2) 启动电脑被控端（另一终端）
cd desktop && python host.py --server ws://服务器IP:8000 --download-dir ./received
# 主动发文件：追加  --send-file /path/to/file.pdf

# 3) 主控端：浏览器访问 http://服务器IP:8000
```

Android 被控端：用 Android Studio 打开 `android/` 或直接 `cd android && ./gradlew assembleDebug`，安装 APK 后在 App 内填写服务端地址；首次需授权**屏幕投射**与**无障碍服务**（远程输入），连接请求会弹窗确认。

被控端启动后显示设备 ID 与临时密码，将其告知控制方即可。

## 五、自动构建与发布到 Releases

`.github/workflows/release.yml` 会在两种情况下触发：

1. **手动**：Actions 页面 → Build & Release → Run workflow
2. **打 tag**：`git tag v1.0.0 && git push --tags`

流水线并行构建并发布以下产物：

| Job | 系统 | 产物 |
|-----|------|------|
| build-windows | windows-latest | `remotedesk-server.exe`、`remotedesk-host.exe` |
| build-linux | ubuntu-latest | `remotedesk-linux-x86_64.tar.gz`（含服务端二进制 + web + 被控端二进制） |
| build-android | ubuntu-latest | `remotedesk-host.apk` |
| release | ubuntu-latest | 汇总以上产物，创建 GitHub Release |

**首次使用步骤：**

```bash
# 1. 在 GitHub 新建一个仓库（例如 remote-desktop），本地初始化并推送
git init
git remote add origin https://github.com/<你的账号>/remote-desktop.git
git add -A && git commit -m "init"
git branch -M main && git push -u origin main

# 2. 打 tag 触发发布（仓库需开启 Actions 的读写权限）
git tag v1.0.0 && git push --tags
```

发布产物即可在仓库 Releases 页面下载。若想本地出包，见各 `*.spec` 与 `android/gradlew`。

## 六、安全设计

- 服务端 `relay-only`，不接触任何屏幕与文件数据；`/api/devices` 仅返回在线 ID 与忙碌状态。
- 每次启动生成新临时密码；连接必须被控端弹窗同意。
- 文件接收路径安全化（防目录穿越），SHA-256 不一致则删除。
- Android 无障碍/屏幕投射必须由用户在系统设置中手动开启。
- 公网部署建议套 HTTPS/WSS 反向代理并限制访问来源。

## 七、当前局限

- 中继模式（非 P2P 打洞），流量经过服务端。
- Android 物理按键注入需自研 IME 或 root/ADB，示例工程默认只启用点击/手势。
- 未含账号体系、固定设备 ID、多显示器选择、语音通话。

## 八、目录结构

```
remote-desktop/
├── server/
│   ├── main.py           # 轻量通道服务端
│   ├── protocol.py       # 统一协议
│   └── server.spec       # PyInstaller 打包
├── desktop/
│   ├── host.py           # 电脑被控端（含文件传输/授权确认）
│   ├── screen.py         # 屏幕捕获
│   ├── input_ctl.py      # 输入控制
│   ├── file_transfer.py  # 分片传输 + SHA-256
│   ├── protocol.py
│   └── host.spec
├── android/              # Kotlin 原生被控端 Gradle 工程
│   └── app/src/main/java/com/remotedesktop/host/*.kt
├── web/index.html        # 主控端单页（内联，无外部依赖）
├── .github/workflows/release.yml
├── requirements.txt
└── README.md
```
