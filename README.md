# RemoteDesk 远程桌面控制系统

一个类似向日葵 / ToDesk / TeamViewer 的**远程协助**程序。架构贴合真实使用方式：

- **服务端**：部署在**有公网 IP 的服务器上，7×24 常驻**，只做轻量通道（转发），不存储任何屏幕/文件数据。Windows 或 Linux 均可。
- **被控端客户端**：运行在需要被别人控制的**电脑（Windows/Linux）或安卓手机**上，按需启动，启动后显示**设备 ID + 验证码**。
- **主控端客户端**：运行在想发起控制的**电脑或安卓手机**上，填入被控端的**设备 ID + 验证码**，即可看到对方屏幕、操作鼠标键盘、双向传文件。
- 所有连接必须由被控端用户**手动确认**，绝不静默接入。

> **重要声明**：仅用于**合法授权**的远程协助或自己的设备管理。请勿用于未经他人同意的访问。

## 一、组成与产物

| 角色 | 平台 | 源码 | Release 产物 |
|------|------|------|------|
| 通道服务端 | Windows / Linux | `server/` | `remotedesk-server.exe` / tar 内的 `remotedesk-server` |
| 被控端 | Windows / Linux | `desktop/host.py` | `remotedesk-host.exe` / tar 内二进制 |
| 主控端 | Windows / Linux | `desktop/controller.py` | `remotedesk-controller.exe` / tar 内二进制 |
| 被控端+主控端（双模式） | Android | `android/` | `remotedesk-android.apk` |

Linux 统一打包为 `remotedesk-linux-x86_64.tar.gz`（在 **glibc 2.31 / Debian 11** 环境构建，兼容 **glibc ≥ 2.31** 的系统，如 Ubuntu 20.04/22.04、Debian 11/12、CentOS 8/9、银河麒麟等）。解压后目录结构如下：

```
remotedesk-linux-x86_64/          # 解压根目录
├── remotedesk-server/            # 服务端二进制 + web/ + config.example.json + protocol.py
├── remotedesk-host/              # 被控端二进制
├── remotedesk-controller/        # 主控端二进制
├── scripts/                      # ★ 部署脚本就在这里（install-server-linux.sh / ...windows.bat）
│   └── install-server-linux.sh
├── README.md
└── requirements.txt              # 仅"源码运行"时需要；用二进制部署无需安装依赖
```

> 若你的系统 glibc < 2.31 或二进制无法运行，见「六、本地源码运行」用系统 Python 启动。

## 二、典型流程

```
① 公网服务器常驻运行服务端（端口 8000，可选访问口令 token）
② 李四想让别人控制自己的电脑 → 启动「被控端」，屏幕显示：设备ID 123456789 / 验证码 abc123
③ 张三在自己电脑/手机启动「主控端」→ 填服务端地址 + 设备ID + 验证码 → 连接
④ 李四电脑弹窗："张三请求控制" → 点「允许」
⑤ 张三看到李四屏幕、操作鼠标键盘、互传文件
```

## 三、服务端公网部署

### Linux（systemd 常驻）

把 tar 包传到服务器，**进入解压后的根目录**执行：

```bash
tar -xzf remotedesk-linux-x86_64.tar.gz
cd remotedesk-linux-x86_64          # 关键：先进入解压根目录
sudo bash scripts/install-server-linux.sh
```

脚本会：校验二进制与 glibc、生成带**随机访问口令**的 `server/config.json`、创建 systemd 服务并设为开机自启。**二进制自带运行环境，无需 pip 安装任何依赖**。管理命令：

```bash
sudo systemctl status remotedesk-server
sudo systemctl restart remotedesk-server
sudo journalctl -u remotedesk-server -f
curl http://服务器IP:8000/api/health
```

> 若报“未找到服务端二进制”，说明你没有进入解压根目录，或 tar 未完整解压——检查 `./remotedesk-server/remotedesk-server` 是否存在。

### Windows（NSSM 常驻）

解压后进入 `scripts` 目录，把 `nssm.exe` 放到该目录，双击 `install-server-windows.bat`，选 `2` 安装为服务（选 1 仅临时测试）。脚本基于 `remotedesk-server.exe` 运行，**无需安装 Python**；访问口令在 `server/config.json` 里修改。

### 配置与安全

`server/config.json`（或环境变量 `RD_TOKEN` / `RD_PORT`）：

```json
{ "token": "强随机口令", "host": "0.0.0.0", "port": 8000, "max_hosts": 200 }
```

- 设置 `token` 后，所有客户端必须在地址后带 `?token=口令`（GUI 里有「访问口令」输入框），防止陌生人占用你的服务器。留空则**仅限可信内网使用**。
- 公网生产环境强烈建议用 Nginx 反向代理并启用 HTTPS/WSS，且用防火墙只放行必要端口。
- 服务端为**纯通道**：只解析信令，屏幕/输入/文件全部透明转发，不落盘、不缓存。

## 四、客户端使用

### 电脑被控端

```bash
remotedesk-host.exe --server ws://公网IP:8000 --token 口令 --download-dir ./received
# 按需主动发文件给控制方：追加 --send-file 文件路径
```

启动后控制台显示**设备 ID**和**验证码**，告知控制方。有人连接时会**弹窗**，需点「是」才建立。无图形环境默认拒绝连接。

### 电脑主控端

```bash
remotedesk-controller.exe
```
在界面填：服务端地址、被控端设备 ID、验证码、（可选）访问口令 → 点「连接」。即可看到远程屏幕、用鼠标键盘操作、点「发送文件」传文件。接收的文件落在 `received/`。

也可命令行预填：`remotedesk-controller.exe --server ws://IP:8000 --device-id 123456789 --password abc123 --token 口令`

### Android（一个 APK 两种角色）

打开 App，右上角「切换角色」：
- **被控端**：填服务端地址（和口令）→ 点「启动被控」→ 授权屏幕投射；显示设备 ID 与验证码；有人连接时弹窗确认。需在系统设置里开启本 App 的**无障碍服务**以允许远程输入。
- **主控端**：填服务端地址、对方设备 ID、验证码 → 点「连接被控端」→ 触摸屏幕即可操作对方，可发送文件，接收文件存于 App 目录。

## 五、文件传输

分片（64KB）+ SHA-256 校验 + 进度 + 取消 + 文件名安全化。经服务端透明转发，服务端不存储。方向双向：主控↔被控。

## 六、本地源码运行（开发）

```bash
pip install -r requirements.txt
# 服务端
cd server && uvicorn main:app --host 0.0.0.0 --port 8000
# 被控端
cd desktop && python host.py --server ws://localhost:8000
# 主控端
cd desktop && python controller.py --server ws://localhost:8000
# Android：Android Studio 打开 android/，或 cd android && ./gradlew assembleDebug
```

## 七、自动构建与发布

`.github/workflows/release.yml` 在打 tag（`git tag v1.2.0 && git push --tags`）或手动触发时，并行构建 Windows 三 exe、Linux tar、Android APK，发布到 GitHub Releases。

**Linux 产物在低 glibc 容器（`python:3.11-bullseye` / glibc 2.31）中构建**，避免高版本系统（如 Ubuntu 24.04）默认构建导致 `GLIBC_2.38 not found` 的兼容性问题。当前Release：**v1.2.0**（修复了旧版 tar 缺 `scripts/` 与 glibc 2.38 兼容问题）。

## 八、安全设计

- 服务端 `relay-only`，不接触屏幕与文件数据；可设访问口令。
- 每次启动被控端生成新验证码；连接必须被控端手动同意。
- 文件接收路径安全化（防穿越），SHA-256 不一致即删除。
- Android 屏幕投射/无障碍必须由用户在系统设置手动开启。
- 公网务必配合 HTTPS/WSS 与防火墙。

## 九、当前局限

- 中继模式（非 P2P 打洞），流量经过服务端。
- Android 物理按键注入需自研 IME 或 root/ADB，示例工程默认启用点击/手势。
- 未含账号体系、固定设备 ID、多显示器、语音通话。

## 十、目录结构

```
remote-desktop/
├── server/        # 轻量通道服务端（main.py / protocol.py / server.spec / config.example.json）
├── desktop/       # host.py 被控端, controller.py 主控端, controller_core.py, screen.py,
│                  # input_ctl.py, file_transfer.py, protocol.py, *.spec
├── android/       # Kotlin 双模式 App（被控/主控）
├── web/           # 主控端网页（可选，服务端托管）
├── scripts/       # Linux/Windows 服务端常驻部署脚本
├── .github/workflows/release.yml
└── requirements.txt
```
