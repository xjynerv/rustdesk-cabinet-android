package com.carriez.flutter_hbb

import org.junit.Assert.*
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

class CaptureGeometryTest {
    @Test fun detectsZtl270WithoutChangingOrdinaryScreens() {
        val raw = CaptureGeometry.Companion.PhysicalSurface(1920, 1080, 3)
        val fixed = CaptureGeometry.resolve(1080, 1920, 540, 960, 0, 270, raw)
        assertEquals(1, fixed.clockwiseTurns)
        assertEquals(960, fixed.captureWidth)
        assertEquals(540, fixed.captureHeight)
        assertEquals(540, fixed.touchX(270))
        assertEquals(1824, fixed.touchY(912))
        assertEquals(-20, fixed.deltaY(-10))
        assertEquals(0, fixed.touchX(-1))
        assertEquals(1919, fixed.touchY(10000))
        assertEquals(0, CaptureGeometry.resolve(1080, 1920, 540, 960, 0, null, raw).clockwiseTurns)
        // 普通手机横屏：系统 rotation 与输入 SurfaceOrientation 一致，不额外旋转。
        assertEquals(0, CaptureGeometry.resolve(1920, 1080, 960, 540, 3, 270, raw).clockwiseTurns)
        assertEquals(0, CaptureGeometry.resolve(1920, 1080, 960, 540, 0, 270, raw).clockwiseTurns)
        assertEquals(0, CaptureGeometry.resolve(1080, 1920, 540, 960, 0, 270, null).clockwiseTurns)
    }

    @Test fun detectsAllVendorDirectionsFromActualGeometry() {
        for (turn in 0..3) {
            val width = if (turn % 2 == 0) 1920 else 1080
            val height = if (turn % 2 == 0) 1080 else 1920
            val raw = CaptureGeometry.Companion.PhysicalSurface(1920, 1080, turn)
            assertEquals((4 - turn) % 4,
                CaptureGeometry.resolve(width, height, width / 2, height / 2, 0, turn * 90, raw).clockwiseTurns)
        }
    }

    @Test fun rotatesWholePixelsAndRemovesRowPadding() {
        val expected = arrayOf(
            intArrayOf(1,2,3,4,5,6), intArrayOf(4,1,5,2,6,3),
            intArrayOf(6,5,4,3,2,1), intArrayOf(3,6,2,5,1,4))
        for (turn in 0..3) {
            val w = if (turn % 2 == 0) 3 else 2
            val h = if (turn % 2 == 0) 2 else 3
            val geometry = CaptureGeometry(w, h, w, h, turn)
            val transformer = RgbaFrameTransformer(geometry)
            val input = ByteBuffer.allocateDirect(32).order(ByteOrder.nativeOrder())
            input.asIntBuffer().put(intArrayOf(1,2,3,999,4,5,6,999))
            val output = transformer.transform(input, 16, 4)
            val values = IntArray(6)
            output.order(ByteOrder.nativeOrder()).asIntBuffer().get(values)
            assertArrayEquals("turn=$turn", expected[turn], values)
            assertEquals(24, output.capacity())
            assertSame(output, transformer.transform(input, 16, 4))
        }
    }

    @Test fun preservesOrdinaryTightlyPackedFrameWithoutCopying() {
        val geometry = CaptureGeometry(3, 2, 3, 2, 0)
        val input = ByteBuffer.allocateDirect(24)
        assertSame(input, RgbaFrameTransformer(geometry).transform(input, 12, 4))
    }

    @Test fun handlesPixelStrideWithoutByteByByteCopying() {
        val input = ByteBuffer.allocateDirect(32).order(ByteOrder.nativeOrder())
        input.asIntBuffer().put(intArrayOf(11,999,12,999,21,999,22,999))
        val geometry = CaptureGeometry(2, 2, 2, 2, 0)
        val output = RgbaFrameTransformer(geometry).transform(input, 16, 8)
        val values = IntArray(4)
        output.order(ByteOrder.nativeOrder()).asIntBuffer().get(values)
        assertArrayEquals(intArrayOf(11,12,21,22), values)
    }
}
