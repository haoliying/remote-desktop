package com.remotedesktop.host

import android.Manifest
import android.accessibilityservice.AccessibilityServiceInfo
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
import android.view.accessibility.AccessibilityManager
import android.widget.Button
import android.widget.EditText
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

class MainActivity : AppCompatActivity() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private lateinit var prefs: SharedPreferences
    private lateinit var logView: TextView
    private lateinit var scroll: ScrollView
    private var relay: RelayClient? = null
    private var capturer: ScreenCapturer? = null
    private var fileTransfer: FileTransfer? = null
    private var projectionResult: Pair<Int, Intent>? = null

    companion object {
        const val REQ_PROJECTION = 1001
        const val REQ_FILE = 1002
        const val REQ_NOTIF = 1003
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = getSharedPreferences("rd", Context.MODE_PRIVATE)

        val root = android.widget.LinearLayout(this).apply {
            orientation = android.widget.LinearLayout.VERTICAL
            setPadding(40, 40, 40, 40)
        }
        val serverEdit = EditText(this).apply {
            hint = getString(R.string.server_hint)
            setText(prefs.getString("server", "ws://192.168.1.10:8000"))
        }
        val btnConnect = Button(this).apply { text = getString(R.string.connect) }
        val btnDisconnect = Button(this).apply { text = getString(R.string.disconnect) }
        val btnPickFile = Button(this).apply { text = "发送文件给控制方" }
        val btnAccessibility = Button(this).apply { text = "开启无障碍服务（远程输入）" }
        logView = TextView(this).apply { textSize = 13f }
        scroll = ScrollView(this).apply { addView(logView) }

        root.addView(serverEdit)
        root.addView(deviceText)
        root.addView(btnConnect)
        root.addView(btnDisconnect)
        root.addView(btnPickFile)
        root.addView(btnAccessibility)
        root.addView(scroll, android.widget.LinearLayout.LayoutParams(
            android.widget.LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))
        setContentView(root)

        requestNotificationsIfNeeded()

        btnAccessibility.setOnClickListener {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }

        btnConnect.setOnClickListener {
            val url = serverEdit.text.toString().trim()
            if (!url.startsWith("ws://") && !url.startsWith("wss://")) {
                Toast.makeText(this, "请输入 ws:// 或 wss:// 开头的地址", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            prefs.edit().putString("server", url).apply()
            requestProjection()
        }

        btnDisconnect.setOnClickListener { stopHost() }

        btnPickFile.setOnClickListener {
            val intent = Intent(Intent.ACTION_GET_CONTENT).apply { type = "*/*" }
            startActivityForResult(intent, REQ_FILE)
        }
    }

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
                if (resultCode == Activity.RESULT_OK && data != null) {
                    projectionResult = resultCode to data
                    startHost(resultCode, data)
                } else {
                    log("未授权屏幕投射，无法共享屏幕")
                }
            }
            REQ_FILE -> {
                if (resultCode == Activity.RESULT_OK && data?.data != null) {
                    fileTransfer?.sendFile(data.data!!)
                }
            }
        }
    }

    private fun startHost(resultCode: Int, data: Intent) {
        val server = prefs.getString("server", "") ?: ""
        stopHost()
        relay = RelayClient(server, scope,
            onEvent = { msg -> handleEvent(msg) },
            onState = { s -> log(s) }
        ).also { it.start() }

        fileTransfer = FileTransfer(this, { obj -> relay?.send(obj) }, scope) { log(it) }

        capturer = ScreenCapturer(this, resultCode, data,
            onFrame = { b64, w, h, sw, sh ->
                relay?.send(P.msg(
                    P.SCREEN, "data" to b64, "width" to w, "height" to h,
                    "screen_width" to sw, "screen_height" to sh
                ))
            }
        ).also { it.start() }

        log("已启动，等待控制方连接请求（需本机确认）")
    }

    private fun stopHost() {
        capturer?.stop(); capturer = null
        relay?.stop(); relay = null
        log("已停止")
    }

    private fun handleEvent(msg: org.json.JSONObject) {
        when (msg.optString("type")) {
            P.REGISTERED -> {
                log("设备 ID：${msg.optString("device_id")}  密码：${msg.optString("password")}")
            }
            P.INCOMING -> {
                val ip = msg.optString("controller_ip")
                androidx.appcompat.app.AlertDialog.Builder(this)
                    .setTitle("远程控制请求")
                    .setMessage("来自 $ip 的用户请求远程控制您的设备。\n\n连接后对方可查看屏幕、操作设备并传输文件。")
                    .setPositiveButton("允许") { _, _ ->
                        relay?.send(P.msg(P.ACCEPT, "request_id" to msg.optString("request_id")))
                        log("已允许连接")
                    }
                    .setNegativeButton("拒绝") { _, _ ->
                        relay?.send(P.msg(P.REJECT, "request_id" to msg.optString("request_id")))
                        log("已拒绝连接")
                    }
                    .show()
            }
            P.CONNECTED -> log("远程控制连接已建立")
            P.PEER_DISCONNECTED -> log("控制方已断开")
            P.INPUT -> {
                val m = msg
                RemoteInputService.instance?.dispatch(
                    m.optString("action"),
                    m.optDouble("x", 0.0).toFloat(), m.optDouble("y", 0.0).toFloat(),
                    m.optString("key", ""), m.optBoolean("down", true),
                    m.optDouble("dx", 0.0).toFloat(), m.optDouble("dy", 0.0).toFloat()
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

    private fun log(s: String) {
        scope.launch {
            logView.append("$s\n")
            scroll.post { scroll.fullScroll(ScrollView.FOCUS_DOWN) }
        }
    }

    private fun isAccessibilityEnabled(): Boolean {
        val am = getSystemService(Context.ACCESSIBILITY_SERVICE) as AccessibilityManager
        return am.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_GENERIC)
            .any { it.resolveInfo.serviceInfo.packageName == packageName }
    }
}
