package com.remotedesktop.host

import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/** WebSocket 通道客户端：注册、收发消息、自动重连。 */
class RelayClient(
    private val serverUrl: String,
    private val scope: CoroutineScope,
    private val onEvent: (JSONObject) -> Unit,
    private val onState: (String) -> Unit,
) {
    private val client = OkHttpClient.Builder()
        .pingInterval(java.time.Duration.ofSeconds(25))
        .build()
    private val socketRef = AtomicReference<WebSocket?>(null)
    private var job: Job? = null
    @Volatile private var closed = false

    fun start() {
        closed = false
        job?.cancel()
        job = scope.launch(Dispatchers.IO) {
            while (isActive && !closed) {
                connectAndWait()
                if (!closed) {
                    onState("连接中断，5 秒后重连…")
                    delay(5000)
                }
            }
        }
    }

    /** 建立连接并阻塞等待其关闭（回调 countDown 唤醒，不空转） */
    private fun connectAndWait() {
        val url = serverUrl.trim().trimEnd('/') + "/ws/host"
        val latch = CountDownLatch(1)
        val listener = object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                onState("已连接服务端")
            }
            override fun onMessage(webSocket: WebSocket, text: String) {
                try { onEvent(JSONObject(text)) } catch (e: Exception) { Log.w("Relay", "bad msg", e) }
            }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                socketRef.compareAndSet(webSocket, null); latch.countDown()
            }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                Log.w("Relay", "ws failure", t)
                socketRef.compareAndSet(webSocket, null); latch.countDown()
            }
        }
        try {
            val ws = client.newWebSocket(Request.Builder().url(url).build(), listener)
            socketRef.set(ws)
            // 每 500ms 检查关闭标志，最多等 1 小时；stop()/断线都会唤醒
            while (!closed && latch.await(500, TimeUnit.MILLISECONDS).not()) { /* wait */ }
        } catch (e: Exception) {
            onState("连接失败：${e.message}")
        } finally {
            socketRef.get()?.cancel()
            socketRef.set(null)
        }
    }

    fun send(obj: JSONObject): Boolean = socketRef.get()?.send(obj.toString()) ?: false

    fun stop() {
        closed = true
        job?.cancel()
        socketRef.get()?.close(1000, "bye")
        socketRef.set(null)
    }
}
