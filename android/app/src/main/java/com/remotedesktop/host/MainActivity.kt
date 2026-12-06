package com.remotedesktop.host

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import org.json.JSONObject

class MainActivity : AppCompatActivity() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private lateinit var prefs: SharedPreferences

    // 公共
    private lateinit var root: LinearLayout
    private lateinit var serverEdit: EditText
    private lateinit var tokenEdit: EditText
    private lateinit var roleLabel: TextView
    private lateinit var logView: TextView
    private lateinit var scroll: ScrollView
    private var relay: RelayClient? = null
    private var fileTransfer: FileTransfer? = null

    // 被控模式
    private var capturer: ScreenCapturer? = null

    // 主控模式
    private var screenView: RemoteScreenView? = null
    private var controllerConnected = false
    private var mode = "host"   // host | controller

    companion object {
        const val REQ_PROJECTION = 1001
        const val REQ_FILE = 1002
        const val REQ_NOTIF = 1003
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = getSharedPreferences("rd", Context.MODE_PRIVATE)

        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(36, 36, 36, 36)
        }
        serverEdit = EditText(this).apply {
            hint = getString(R.string.server_hint)
            setText(prefs.getString("server", "ws://192.168.1.10:8000"))
        }
        tokenEdit = EditText(this).apply {
            hint = "访问口令（服务端未设置可留空）"
            setText(prefs.getString("token", ""))
        }
        roleLabel = TextView(this).apply { textSize = 14f; gravity = Gravity.CENTER }

        val btnToggleMode = Button(this).apply { text = "切换角色：当前【被控端】" }
        logView = TextView(this).apply { textSize = 13f }
        scroll = ScrollView(this).apply { addView(logView) }

        root.addView(roleLabel)
        root.addView(btnToggleMode)
        root.addView(serverEdit)
        root.addView(tokenEdit)
        // 具体控件由 renderHost/renderController 添加
        setContentView(root)

        requestNotificationsIfNeeded()
        renderHost()

        btnToggleMode.setOnClickListener {
            stopAll()
            mode = if (mode == "host") "controller" else "host"
            btnToggleMode.text = if (mode == "host") "切换角色：当前【被控端】"
                                 else "切换角色：当前【主控端】"
            if (mode == "host") renderHost() else renderController()
        }
    }

    private fun clearDynamic() {
        // 保留前 4 个（roleLabel / 切换按钮 / serverEdit / tokenEdit），移除其余
        while (root.childCount > 4) root.removeViewAt(root.childCount - 1)
    }

    // ---------------- 被控端 UI ----------------
    private fun renderHost() {
        clearDynamic()
        roleLabel.text = "角色：被控端（别人连接你，需本机确认）"
        val devEdit = EditText(this).apply { hint = "验证码由本程序启动后自动生成，无需填写" }
        val btnConnect = Button(this).apply { text = "启动被控（需授权屏幕投射）" }
        val btnStop = Button(this).apply { text = "停止" }
        val btnFile = Button(this).apply { text = "发送文件给控制方" }
        val btnA11y = Button(this).apply { text = "开启无障碍服务（远程输入）" }

        root.addView(devEdit)
        root.addView(btnConnect)
        root.addView(btnStop)
        root.addView(btnFile)
        root.addView(btnA11y)
        root.addView(scroll, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))

        btnA11y.setOnClickListener { startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) }
        btnConnect.setOnClickListener {
            val url = serverEdit.text.toString().trim()
            if (!validServer(url)) return@setOnClickListener
            prefs.edit().putString("server", url)
                .putString("token", tokenEdit.text.toString().trim()).apply()
            requestProjection()
        }
        btnStop.setOnClickListener { stopHost(); log("已停止被控") }
        btnFile.setOnClickListener {
            startActivityForResult(Intent(Intent.ACTION_GET_CONTENT).apply { type = "*/*" }, REQ_FILE)
        }
    }

    // ---------------- 主控端 UI ----------------
    private fun renderController() {
        clearDynamic()
        roleLabel.text = "角色：主控端（输入对方设备 ID + 验证码去控制）"
        val devEdit = EditText(this).apply {
            hint = "被控端设备 ID（9 位）"
            setText(prefs.getString("dev", ""))
        }
        val pwdEdit = EditText(this).apply {
            hint = "验证码（6 位）"
            setText(prefs.getString("pwd", ""))
        }
        val btnConnect = Button(this).apply { text = "连接被控端" }
        val btnStop = Button(this).apply { text = "断开" }
        val btnFile = Button(this).apply { text = "发送文件到被控端" }

        screenView = RemoteScreenView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            setBackgroundColor(0xFF0B0C0F.toInt())
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f)
        }

        root.addView(devEdit)
        root.addView(pwdEdit)
        root.addView(btnConnect)
        root.addView(btnStop)
        root.addView(btnFile)
        root.addView(screenView)
        root.addView(scroll, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 160))

        btnConnect.setOnClickListener {
            val url = serverEdit.text.toString().trim()
            val dev = devEdit.text.toString().trim()
            val pwd = pwdEdit.text.toString().trim()
            if (!validServer(url)) return@setOnClickListener
            if (dev.length != 9 || !dev.all { it.isDigit() }) {
                Toast.makeText(this, "设备 ID 为 9 位数字", Toast.LENGTH_SHORT).show(); return@setOnClickListener
            }
            if (pwd.isEmpty()) {
                Toast.makeText(this, "请输入验证码", Toast.LENGTH_SHORT).show(); return@setOnClickListener
            }
            prefs.edit().putString("server", url).putString("dev", dev)
                .putString("pwd", pwd).putString("token", tokenEdit.text.toString().trim()).apply()
            startController(url, dev, pwd)
        }
        btnStop.setOnClickListener { stopController(); log("已断开") }
        btnFile.setOnClickListener {
            startActivityForResult(Intent(Intent.ACTION_GET_CONTENT).apply { type = "*/*" }, REQ_FILE)
        }
    }

    private fun validServer(url: String): Boolean {
        if (!url.startsWith("ws://") && !url.startsWith("wss://")) {
            Toast.makeText(this, "请输入 ws:// 或 wss:// 开头的地址", Toast.LENGTH_SHORT).show()
            return false
        }
        return true
    }

    // ---------------- 生命周期 ----------------
    private fun requestNotificationsIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIF)
        }
    }

    private fun requestProjection() {
        val mpm = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        startActivityForResult(mpm.createScreenCaptureIntent(), REQ_PROJECTION)
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        when (requestCode) {
            REQ_PROJECTION -> {
                if (resultCode == Activity.RESULT_OK && data != null) startHost(data)
                else log("未授权屏幕投射，无法共享屏幕")
            }
            REQ_FILE -> {
                if (resultCode == Activity.RESULT_OK && data?.data != null) {
                    fileTransfer?.sendFile(data.data!!)
                }
            }
        }
    }

    // ---------------- 被控逻辑 ----------------
    private fun startHost(data: Intent) {
        val server = prefs.getString("server", "") ?: ""
        stopHost()
        relay = RelayClient(server, scope,
            onEvent = { handleHostEvent(it) }, onState = { log(it) },
            role = "host", token = tokenEdit.text.toString().trim()
        ).also { it.start() }
        fileTransfer = FileTransfer(this, { obj -> relay?.send(obj) }, scope) { log(it) }
        capturer = ScreenCapturer(this, Activity.RESULT_OK, data,
            onFrame = { b64, w, h, sw, sh ->
                relay?.send(P.msg(P.SCREEN, "data" to b64, "width" to w, "height" to h,
                                  "screen_width" to sw, "screen_height" to sh))
            }
        ).also { it.start() }
        log("被控已启动，等待控制方请求（需本机确认）")
    }

    private fun stopHost() {
        capturer?.stop(); capturer = null
        relay?.stop(); relay = null
        fileTransfer = null
    }

    private fun handleHostEvent(msg: JSONObject) {
        when (msg.optString("type")) {
            P.REGISTERED -> log("设备 ID：${msg.optString("device_id")}  验证码：${msg.optString("password")}")
            P.INCOMING -> {
                val ip = msg.optString("controller_ip")
                AlertDialog.Builder(this)
                    .setTitle("远程控制请求")
                    .setMessage("来自 $ip 的用户请求远程控制您的设备。\n\n连接后对方可查看屏幕、操作设备并传输文件。")
                    .setPositiveButton("允许") { _, _ ->
                        relay?.send(P.msg(P.ACCEPT, "request_id" to msg.optString("request_id")))
                        log("已允许连接")
                    }
                    .setNegativeButton("拒绝") { _, _ ->
                        relay?.send(P.msg(P.REJECT, "request_id" to msg.optString("request_id")))
                        log("已拒绝连接")
                    }.show()
            }
            P.CONNECTED -> log("远程控制连接已建立")
            P.PEER_DISCONNECTED -> log("控制方已断开")
            P.INPUT -> {
                RemoteInputService.instance?.dispatch(
                    msg.optString("action"),
                    msg.optDouble("x", 0.0).toFloat(), msg.optDouble("y", 0.0).toFloat(),
                    msg.optString("key", ""), msg.optBoolean("down", true),
                    msg.optDouble("dx", 0.0).toFloat(), msg.optDouble("dy", 0.0).toFloat()
                )
            }
            P.FILE_OFFER -> fileTransfer?.onOffer(msg)
            P.FILE_CHUNK -> fileTransfer?.onChunk(msg)
            P.FILE_END -> fileTransfer?.onEnd(msg)
            P.FILE_CANCEL -> fileTransfer?.onCancel(msg)
            P.FILE_ACCEPT -> fileTransfer?.onAccept(msg)
            P.ERROR -> log("错误：${msg.optString("reason")}")
        }
    }

    // ---------------- 主控逻辑 ----------------
    private fun startController(server: String, dev: String, pwd: String) {
        stopController()
        controllerConnected = false
        relay = RelayClient(server, scope,
            onEvent = { handleControllerEvent(it) }, onState = { log(it) },
            role = "controller", token = tokenEdit.text.toString().trim(),
            onOpenSend = { P.msg(P.CONNECT_REQUEST, "device_id" to dev, "password" to pwd) }
        ).also { it.start() }
        fileTransfer = FileTransfer(this, { obj -> relay?.send(obj) }, scope) { log(it) }
        screenView?.setInputSender { obj -> relay?.send(obj) }
        log("正在连接被控端 $dev …")
    }

    private fun stopController() {
        relay?.stop(); relay = null
        fileTransfer = null
        controllerConnected = false
        screenView?.setImageBitmap(null)
    }

    private fun handleControllerEvent(msg: JSONObject) {
        when (msg.optString("type")) {
            P.CONNECTED -> { controllerConnected = true; log("连接成功，正在接收画面") }
            P.REJECT -> { log("连接被拒绝：${msg.optString("reason")}")
                Toast.makeText(this, "被拒绝：${msg.optString("reason")}", Toast.LENGTH_SHORT).show() }
            P.PEER_DISCONNECTED -> { controllerConnected = false; log("对方已断开")
                screenView?.setImageBitmap(null) }
            P.SCREEN -> screenView?.render(msg)
            P.FILE_OFFER -> fileTransfer?.onOffer(msg)
            P.FILE_CHUNK -> fileTransfer?.onChunk(msg)
            P.FILE_END -> fileTransfer?.onEnd(msg)
            P.FILE_CANCEL -> fileTransfer?.onCancel(msg)
            P.FILE_ACCEPT -> fileTransfer?.onAccept(msg)
            P.ERROR -> log("错误：${msg.optString("reason")}")
        }
    }

    private fun stopAll() {
        stopHost(); stopController()
    }

    override fun onDestroy() {
        stopAll()
        super.onDestroy()
    }

    private fun log(s: String) {
        scope.launch {
            logView.append("$s\n")
            scroll.post { scroll.fullScroll(ScrollView.FOCUS_DOWN) }
        }
    }
}
