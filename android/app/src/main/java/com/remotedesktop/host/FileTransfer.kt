package com.remotedesktop.host

import android.content.Context
import android.net.Uri
import android.util.Base64
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/** Android 端文件传输：接收文件到 Downloads，发送文件（按 Uri）。 */
class FileTransfer(
    private val context: Context,
    private val send: (JSONObject) -> Unit,
    private val scope: CoroutineScope,
    private val onLog: (String) -> Unit,
) {
    private val incoming = mutableMapOf<String, Incoming>()

    private data class Incoming(
        val id: String, val name: String, val size: Long,
        val sha256: String, val chunks: Int,
        val parts: MutableMap<Int, ByteArray> = mutableMapOf(),
    )

    fun onOffer(m: JSONObject) {
        val id = m.optString("id")
        if (id.isEmpty()) return
        incoming[id] = Incoming(
            id,
            safeName(m.optString("name")),
            m.optLong("size"),
            m.optString("sha256"),
            m.optInt("chunks", 1),
        )
        onLog("收到文件：${incoming[id]!!.name} (${m.optLong("size")} 字节)")
        send(P.msg(P.FILE_ACCEPT, "id" to id, "accepted" to true))
    }

    fun onChunk(m: JSONObject) {
        val info = incoming[m.optString("id")] ?: return
        val seq = m.optInt("seq")
        info.parts[seq] = Base64.decode(m.optString("data"), Base64.NO_WRAP)
        if (info.parts.size % 10 == 0) {
            send(P.msg(P.FILE_PROGRESS, "id" to info.id, "received" to info.parts.size))
        }
    }

    fun onEnd(m: JSONObject) {
        val id = m.optString("id")
        val info = incoming.remove(id) ?: return
        scope.launch(Dispatchers.IO) {
            try {
                val dir = File(context.getExternalFilesDir(null), "received").apply { mkdirs() }
                var target = File(dir, info.name)
                var i = 1
                while (target.exists()) {
                    target = File(dir, "${info.name}.$i"); i++
                }
                target.outputStream().use { out ->
                    for (i in 0 until info.chunks) out.write(info.parts[i] ?: continue)
                }
                val actual = sha256(target)
                if (actual.equals(info.sha256, ignoreCase = true)) {
                    onLog("文件接收成功：${target.absolutePath}")
                } else {
                    target.delete()
                    onLog("文件校验失败，已删除")
                }
                send(P.msg(P.FILE_PROGRESS, "id" to id, "received" to info.chunks))
            } catch (e: Exception) {
                onLog("文件写入失败：${e.message}")
            }
        }
    }

    fun onCancel(m: JSONObject) {
        incoming.remove(m.optString("id"))
        onLog("文件传输已取消：${m.optString("reason")}")
    }

    /** 发送一个本地文件（通过 content Uri） */
    fun sendFile(uri: Uri) {
        scope.launch(Dispatchers.IO) {
            try {
                val name = queryName(uri) ?: "file"
                val bytes = context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                    ?: throw Exception("无法读取文件")
                val id = java.util.UUID.randomUUID().toString().replace("-", "")
                val digest = sha256(bytes)
                val chunks = maxOf(1, (bytes.size + P.CHUNK_SIZE - 1) / P.CHUNK_SIZE)
                send(P.msg(
                    P.FILE_OFFER, "id" to id, "name" to safeName(name),
                    "size" to bytes.size, "sha256" to digest, "chunks" to chunks
                ))
                // 等待对端 file_accept 后再发送分片（简化：接受状态由 accepting 集合跟踪）
                pendingSends[id] = SendJob(bytes, chunks)
                onLog("已声明发送文件：$name，等待对方确认")
            } catch (e: Exception) {
                onLog("发送文件失败：${e.message}")
            }
        }
    }

    private data class SendJob(val bytes: ByteArray, val chunks: Int)
    private val pendingSends = mutableMapOf<String, SendJob>()

    fun onAccept(m: JSONObject) {
        val id = m.optString("id")
        val job = pendingSends.remove(id) ?: return
        if (!m.optBoolean("accepted")) return
        scope.launch(Dispatchers.IO) {
            for (i in 0 until job.chunks) {
                val from = i * P.CHUNK_SIZE
                val to = minOf(from + P.CHUNK_SIZE, job.bytes.size)
                val b64 = Base64.encodeToString(job.bytes.copyOfRange(from, to), Base64.NO_WRAP)
                send(P.msg(P.FILE_CHUNK, "id" to id, "seq" to i, "data" to b64))
            }
            send(P.msg(P.FILE_END, "id" to id))
            onLog("文件发送完成")
        }
    }

    private fun queryName(uri: Uri): String? {
        val cursor = context.contentResolver.query(uri, null, null, null, null)
        cursor?.use {
            val idx = it.getColumnIndex(android.provider.OpenableColumns.DISPLAY_NAME)
            if (idx >= 0 && it.moveToFirst()) return it.getString(idx)
        }
        return uri.lastPathSegment
    }

    private fun safeName(name: String): String =
        name.replace(Regex("[/\\\\:*?\"<>|]"), "_").takeLast(120).ifEmpty { "unnamed" }

    private fun sha256(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    private fun sha256(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(1 shl 20)
            while (true) {
                val n = input.read(buf)
                if (n <= 0) break
                md.update(buf, 0, n)
            }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }
}
