package com.remotedesktop.host

import android.content.Context
import android.graphics.BitmapFactory
import android.util.AttributeSet
import android.util.Base64
import android.view.MotionEvent
import android.widget.ImageView
import org.json.JSONObject
import kotlin.math.abs

/**
 * 主控端屏幕显示 + 触摸输入视图。
 * 显示被控端发来的 base64 JPEG 帧；把触摸映射为远程输入事件。
 */
class RemoteScreenView @JvmOverloads constructor(context: Context, attrs: AttributeSet? = null) : ImageView(context, attrs) {

    private var screenW = 1
    private var screenH = 1
    private var imgW = 1
    private var imgH = 1
    private var sendInput: ((JSONObject) -> Unit)? = null
    private var lastX = 0f
    private var lastY = 0f
    private var downX = 0f
    private var downY = 0f

    fun setInputSender(fn: (JSONObject) -> Unit) { sendInput = fn }

    fun render(msg: JSONObject) {
        try {
            val bytes = Base64.decode(msg.optString("data"), Base64.NO_WRAP)
            val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: return
            screenW = msg.optInt("screen_width", bmp.width)
            screenH = msg.optInt("screen_height", bmp.height)
            imgW = bmp.width
            imgH = bmp.height
            post { setImageBitmap(bmp) }
        } catch (_: Exception) {}
    }

    /** 视图坐标 -> 远程屏幕坐标 */
    private fun map(e: MotionEvent): Pair<Float, Float> {
        val sx = screenW.toFloat() / width.coerceAtLeast(1)
        val sy = screenH.toFloat() / height.coerceAtLeast(1)
        return (e.x * sx).coerceIn(0f, screenW.toFloat()) to
               (e.y * sy).coerceIn(0f, screenH.toFloat())
    }

    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (sendInput == null) return false
        val (x, y) = map(e)
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN, MotionEvent.ACTION_POINTER_DOWN -> {
                downX = e.x; downY = e.y; lastX = e.x; lastY = e.y
                sendInput!!(P.msg("mouse_move", "x" to x, "y" to y))
                sendInput!!(P.msg("mouse_click", "x" to x, "y" to y,
                                 "button" to "left", "down" to true))
                performClick()
            }
            MotionEvent.ACTION_MOVE -> {
                // 轻微移动不重复点击，仅上报移动（用于拖拽场景）
                if (abs(e.x - lastX) > 2 || abs(e.y - lastY) > 2) {
                    sendInput!!(P.msg("mouse_move", "x" to x, "y" to y))
                    lastX = e.x; lastY = e.y
                }
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP -> {
                // 若移动距离小，视为点击抬起；否则视为拖拽结束
                if (abs(e.x - downX) < 12 && abs(e.y - downY) < 12) {
                    sendInput!!(P.msg("mouse_click", "x" to x, "y" to y,
                                     "button" to "left", "down" to false))
                }
            }
        }
        return true
    }

    override fun performClick(): Boolean = super.performClick()
}
