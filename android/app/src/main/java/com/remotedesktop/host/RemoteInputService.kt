package com.remotedesktop.host

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.os.Build
import android.util.Log
import android.view.KeyEvent
import android.view.accessibility.AccessibilityEvent
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * 无障碍服务：把远程输入事件注入系统。
 * 必须在系统设置中由用户手动开启，Android 不允许程序自我授权。
 */
class RemoteInputService : AccessibilityService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {}
    override fun onInterrupt() {}

    fun dispatch(action: String, x: Float, y: Float, key: String?, down: Boolean?, dx: Float?, dy: Float?) {
        when (action) {
            "mouse_move" -> { /* 触摸式控制无悬停，忽略移动 */ }
            "mouse_click" -> click(x, y, down != false)
            "mouse_scroll" -> scroll(x, y, dx ?: 0f, dy ?: 0f)
            "key_down" -> key(key, true)
            "key_up" -> key(key, false)
        }
    }

    private fun click(x: Float, y: Float, down: Boolean) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) return
        val path = Path().apply { moveTo(x, y) }
        val stroke = GestureDescription.StrokeDescription(path, 0, 80L)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        dispatchGesture(gesture, null, null)
    }

    private fun scroll(x: Float, y: Float, dx: Float, dy: Float) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) return
        val path = Path().apply {
            moveTo(x, y)
            lineTo(x + dx, y + dy)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0, 120L)
        dispatchGesture(GestureDescription.Builder().addStroke(stroke).build(), null, null)
    }

    private fun key(key: String?, down: Boolean) {
        val code = keyCode(key ?: return) ?: return
        performGlobalAction(GLOBAL_ACTION_BACK).let { /* no-op */ }
        // AccessibilityService 无法直接注入物理按键；这里保留逻辑钩子。
        // 完整键盘注入需配合自研输入法(IME)或 root/ADB shell，示例工程不默认启用。
        Log.d("RemoteInput", "key=$key down=$down code=$code")
    }

    private fun keyCode(key: String): Int? = mapOf(
        "Enter" to KeyEvent.KEYCODE_ENTER,
        "Backspace" to KeyEvent.KEYCODE_DEL,
        "Escape" to KeyEvent.KEYCODE_ESCAPE,
        "Esc" to KeyEvent.KEYCODE_ESCAPE,
        "ArrowUp" to KeyEvent.KEYCODE_DPAD_UP,
        "ArrowDown" to KeyEvent.KEYCODE_DPAD_DOWN,
        "ArrowLeft" to KeyEvent.KEYCODE_DPAD_LEFT,
        "ArrowRight" to KeyEvent.KEYCODE_DPAD_RIGHT,
        " " to KeyEvent.KEYCODE_SPACE,
    )[key] ?: key.singleOrNull()?.uppercaseChar()?.let { KeyEvent.KEYCODE_A + (it.code - 'A'.code) }

    companion object {
        @Volatile var instance: RemoteInputService? = null
    }

    override fun onCreate() {
        super.onCreate()
        instance = this
    }

    override fun onDestroy() {
        instance = null
        super.onDestroy()
    }
}
