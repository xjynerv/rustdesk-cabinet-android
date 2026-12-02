package com.carriez.flutter_hbb

import android.util.Log
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.math.abs

/** 所有传给电脑的像素均使用 Android 逻辑坐标，不把固件旋转带进输入协议。 */
data class CaptureGeometry(
    val logicalWidth: Int,
    val logicalHeight: Int,
    val outputWidth: Int,
    val outputHeight: Int,
    val clockwiseTurns: Int
) {
    val captureWidth: Int get() = if (clockwiseTurns % 2 == 0) outputWidth else outputHeight
    val captureHeight: Int get() = if (clockwiseTurns % 2 == 0) outputHeight else outputWidth

    fun touchX(x: Int): Int = (x.toLong() * logicalWidth / outputWidth).toInt().coerceIn(0, logicalWidth - 1)
    fun touchY(y: Int): Int = (y.toLong() * logicalHeight / outputHeight).toInt().coerceIn(0, logicalHeight - 1)
    fun deltaX(x: Int): Int = (x.toLong() * logicalWidth / outputWidth).toInt()
    fun deltaY(y: Int): Int = (y.toLong() * logicalHeight / outputHeight).toInt()

    companion object {
        data class PhysicalSurface(val width: Int, val height: Int, val turns: Int)

        fun resolve(
            logicalWidth: Int, logicalHeight: Int, outputWidth: Int, outputHeight: Int,
            displayTurns: Int, vendorDegrees: Int?, surface: PhysicalSurface?
        ): CaptureGeometry {
            var compensation = 0
            // 普通 Android 旋转已由系统处理。只有厂商属性、物理方向和宽高同时吻合才补偿。
            if (vendorDegrees != null && vendorDegrees % 90 == 0 && surface != null) {
                val physicalTurns = (surface.turns - displayTurns + 4) % 4
                val vendorTurns = ((vendorDegrees / 90 - displayTurns) % 4 + 4) % 4
                val candidate = (4 - physicalTurns) % 4
                val rotatedWidth = if (candidate % 2 == 0) surface.width else surface.height
                val rotatedHeight = if (candidate % 2 == 0) surface.height else surface.width
                val logicalAspect = logicalWidth.toDouble() / logicalHeight
                val physicalAspect = rotatedWidth.toDouble() / rotatedHeight
                if (physicalTurns != 0 && physicalTurns == vendorTurns &&
                    abs(physicalAspect / logicalAspect - 1.0) < 0.03) {
                    compensation = candidate
                }
            }
            return CaptureGeometry(logicalWidth, logicalHeight, outputWidth, outputHeight, compensation)
        }
    }
}

/** 只在显示配置变化时读一次，不在逐帧路径执行 root 命令。 */
object CaptureHardwareProbe {
    private val executor = Executors.newSingleThreadExecutor { task ->
        Thread(task, "capture-geometry-probe").apply { isDaemon = true }
    }
    private var lastKey = ""
    private var lastSurface: CaptureGeometry.Companion.PhysicalSurface? = null

    private fun property(name: String): Int? = try {
        Class.forName("android.os.SystemProperties").getMethod("get", String::class.java)
            .invoke(null, name)?.toString()?.toIntOrNull()
    } catch (_: Exception) { null }

    @Synchronized
    fun detect(width: Int, height: Int, outputWidth: Int, outputHeight: Int, displayTurns: Int): CaptureGeometry {
        val vendor = property("persist.ztl.hwrotation") ?: property("persist.sys.orientation")
        val key = "$width:$height:$displayTurns:$vendor"
        if (key != lastKey) {
            lastKey = key
            lastSurface = null
            if (vendor != null && vendor % 360 != 0) {
                val future = executor.submit<String> {
                    val process = Runtime.getRuntime().exec(arrayOf("su", "0", "dumpsys", "input"))
                    try { process.inputStream.bufferedReader().use { it.readText() } }
                    finally { process.destroy() }
                }
                try {
                    val text = future.get(2, TimeUnit.SECONDS)
                    val pattern = Regex("SurfaceWidth:\\s*(\\d+)px.*?SurfaceHeight:\\s*(\\d+)px.*?SurfaceOrientation:\\s*([0-3])", RegexOption.DOT_MATCHES_ALL)
                    lastSurface = pattern.findAll(text).map { match ->
                        CaptureGeometry.Companion.PhysicalSurface(
                            match.groupValues[1].toInt(), match.groupValues[2].toInt(), match.groupValues[3].toInt())
                    }.firstOrNull { it.width > 0 && it.height > 0 }
                } catch (e: Exception) {
                    future.cancel(true)
                    Log.w("CABINET_GEOMETRY", "无法读取物理方向，保持原版采屏", e)
                }
            }
        }
        return CaptureGeometry.resolve(width, height, outputWidth, outputHeight, displayTurns, vendor, lastSurface)
            .also { Log.i("CABINET_GEOMETRY", "vendor=$vendor displayTurns=$displayTurns physical=$lastSurface geometry=$it capture=${it.captureWidth}x${it.captureHeight}") }
    }
}

object RemoteScreenGeometry {
    @Volatile var current: CaptureGeometry? = null

    // 正常屏幕保留原版行为；修正后的画面已经是竖屏，输入只缩放，不能再旋转一次。
    fun x(value: Int): Int = current?.takeIf { it.clockwiseTurns != 0 }?.touchX(value) ?: (value * SCREEN_INFO.scale)
    fun y(value: Int): Int = current?.takeIf { it.clockwiseTurns != 0 }?.touchY(value) ?: (value * SCREEN_INFO.scale)
    fun dx(value: Int): Int = current?.takeIf { it.clockwiseTurns != 0 }?.deltaX(value) ?: (value * SCREEN_INFO.scale)
    fun dy(value: Int): Int = current?.takeIf { it.clockwiseTurns != 0 }?.deltaY(value) ?: (value * SCREEN_INFO.scale)
}
