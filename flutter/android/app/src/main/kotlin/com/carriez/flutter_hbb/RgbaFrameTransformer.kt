package com.carriez.flutter_hbb

import java.nio.ByteBuffer
import java.nio.ByteOrder

/** 按完整 RGBA 像素拷贝。大数组、输出直接缓冲区均随采集器创建一次并反复使用。 */
class RgbaFrameTransformer(private val geometry: CaptureGeometry) {
    private val width = geometry.captureWidth
    private val height = geometry.captureHeight
    private val packed = IntArray(width * height)
    private val rotated = if (geometry.clockwiseTurns == 0) packed else IntArray(width * height)
    private val output = ByteBuffer.allocateDirect(width * height * 4).order(ByteOrder.nativeOrder())
    private val outputInts = output.asIntBuffer()

    fun transform(source: ByteBuffer, rowStride: Int, pixelStride: Int): ByteBuffer {
        require(pixelStride >= 4 && pixelStride % 4 == 0 && rowStride % 4 == 0)
        // 普通紧密 RGBA 帧直接交给原来的 Rust 接口，不增加额外拷贝。
        if (geometry.clockwiseTurns == 0 && pixelStride == 4 && rowStride == width * 4 &&
            source.capacity() == width * height * 4) {
            source.rewind()
            return source
        }
        val sourceInts = source.duplicate().order(ByteOrder.nativeOrder()).asIntBuffer()
        val rowWords = rowStride / 4
        val pixelWords = pixelStride / 4
        for (y in 0 until height) {
            val row = y * width
            if (pixelWords == 1) {
                sourceInts.position(y * rowWords)
                sourceInts.get(packed, row, width)
            } else {
                var input = y * rowWords
                for (x in 0 until width) {
                    packed[row + x] = sourceInts.get(input)
                    input += pixelWords
                }
            }
        }
        when (geometry.clockwiseTurns) {
            1 -> {
                var target = 0
                for (y in 0 until width) {
                    var input = (height - 1) * width + y
                    for (x in 0 until height) {
                        rotated[target++] = packed[input]
                        input -= width
                    }
                }
            }
            2 -> {
                var input = packed.size - 1
                for (target in rotated.indices) rotated[target] = packed[input--]
            }
            3 -> {
                var target = 0
                for (y in 0 until width) {
                    var input = width - 1 - y
                    for (x in 0 until height) {
                        rotated[target++] = packed[input]
                        input += width
                    }
                }
            }
        }
        outputInts.clear()
        outputInts.put(rotated)
        output.rewind()
        return output
    }
}
