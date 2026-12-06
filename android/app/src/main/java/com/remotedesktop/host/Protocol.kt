package com.remotedesktop.host

import org.json.JSONObject

/** 消息类型常量（与 server/protocol.py 一致） */
object P {
    const val REGISTERED = "registered"
    const val CONNECT_REQUEST = "connect_request"
    const val INCOMING = "incoming"
    const val ACCEPT = "accept"
    const val REJECT = "reject"
    const val CONNECTED = "connected"
    const val PEER_DISCONNECTED = "peer_disconnected"
    const val ERROR = "error"

    const val SCREEN = "screen"
    const val INPUT = "input"

    const val FILE_OFFER = "file_offer"
    const val FILE_ACCEPT = "file_accept"
    const val FILE_CHUNK = "file_chunk"
    const val FILE_END = "file_end"
    const val FILE_PROGRESS = "file_progress"
    const val FILE_CANCEL = "file_cancel"

    const val CHUNK_SIZE = 48 * 1024

    fun msg(type: String, vararg pairs: Pair<String, Any?>): JSONObject {
        val o = JSONObject()
        o.put("type", type)
        o.put("ts", System.currentTimeMillis())
        pairs.forEach { (k, v) -> o.put(k, v) }
        return o
    }
}
