package com.remotedesktop.host

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.ImageFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.util.DisplayMetrics
import android.view.WindowManager
import java.io.ByteArrayOutputStream

/** 使用 MediaProjection 捕获屏幕，输出 base64 JPEG 帧。 */
class ScreenCapturer(
    private val context: Context,
    private val resultCode: Int,
    private val data: Intent,
    private val onFrame: (String, Int, Int, Int, Int) -> Unit,
) {
    private var projection: MediaProjection? = null
    private var virtualDisplay: VirtualDisplay? = null
    private var imageReader: ImageReader? = null
    private val handler = Handler(Looper.getMainLooper())
    private var running = false
    private var density = 1

    fun start() {
        val mpm = context.getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        projection = mpm.getMediaProjection(resultCode, data)
        val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val metrics = DisplayMetrics()
        @Suppress("DEPRECATION")
        wm.defaultDisplay.getMetrics(metrics)
        density = metrics.densityDpi
        val w = metrics.widthPixels
        val h = metrics.heightPixels
        val maxW = 1280
        val scale = if (w > maxW) maxW.toFloat() / w else 1f
        val dw = (w * scale).toInt()
        val dh = (h * scale).toInt()

        imageReader = ImageReader.newInstance(dw, dh, ImageFormat.JPEG, 2)
        imageReader?.setOnImageAvailableListener({ reader ->
            val image = reader.acquireLatestImage() ?: return@setOnImageAvailableListener
            try {
                val plane = image.planes[0]
                val buffer = plane.buffer
                val bytes = ByteArray(buffer.remaining())
                buffer.get(bytes)
                // JPEG 字节流直接 base64，无需再编码 Bitmap
                val b64 = Base64.encodeToString(bytes, Base64.NO_WRAP)
                onFrame(b64, dw, dh, w, h)
            } catch (_: Exception) {
            } finally {
                image.close()
            }
        }, handler)

        virtualDisplay = projection?.createVirtualDisplay(
            "RemoteDeskCapture", dw, dh, density,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
            imageReader?.surface, null, handler
        )
        running = true
    }

    fun stop() {
        running = false
        virtualDisplay?.release()
        imageReader?.close()
        projection?.stop()
        virtualDisplay = null
        imageReader = null
        projection = null
    }

    fun isRunning() = running
}
