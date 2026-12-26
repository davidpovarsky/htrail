package com.davidpovarsky.pureline

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.nio.channels.FileChannel
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** The detection engine on the phone itself: YOLOX and YuNet find people, SigLIP 2 judges each. Nothing leaves the phone. One caller at a time. */
class Eye(context: Context) : AutoCloseable {
    private val environment = OrtEnvironment.getEnvironment()
    private val assets = context.assets
    // Half of the processors: the app the person is using needs the others.
    private val threads = (Runtime.getRuntime().availableProcessors() / 2).coerceIn(1, 4)
    private val bodies = session("yolox_nano.onnx")
    private val heads = session("yunet.onnx")
    private val judge = session("siglip2_vision.onnx")
    private val texts: Array<FloatArray>
    private val paint = Paint(Paint.FILTER_BITMAP_FLAG)
    private val pixels = IntArray(BODY * BODY)

    init {
        val numbers = ByteBuffer.wrap(assets.open("models/texts.bin").use { it.readBytes() }).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        texts = Array(numbers.remaining() / SIZE) { FloatArray(SIZE).also(numbers::get) }
        check(texts.size == 3 + NUDE + ORDINARY)
    }

    private fun session(name: String): OrtSession = OrtSession.SessionOptions().use { options ->
        options.setIntraOpNumThreads(threads)
        options.setInterOpNumThreads(1)
        options.addConfigEntry("session.intra_op.allow_spinning", "0") // waiting threads would burn the battery
        assets.openFd("models/$name").use { file ->
            val bytes = file.createInputStream().channel.map(FileChannel.MapMode.READ_ONLY, file.startOffset, file.declaredLength)
            environment.createSession(bytes, options)
        }
    }

    class Person(val box: Box, val crops: List<Crop>)

    fun find(screen: Bitmap): List<Person> {
        val people = ScreenRules.once(ScreenRules.tiles(screen.width, screen.height).flatMap { tile -> bodies(screen, tile) })
        val faces = ScreenRules.once(faces(screen)).filter { min(it.box.width, it.box.height) >= 10 }
        val free = faces.toMutableList()
        val found = people.filter { min(it.box.width, it.box.height) >= 24 }.take(MOST).map { person ->
            val own = faces.filter { it.box.overlap(person.box) > .7f * it.box.area }
            free -= own.toSet()
            Person(person.box, ScreenRules.bodyCrops(person.box) + own.map { ScreenRules.headCrop(it.box) })
        }
        // A face without a body is still a person: a portrait, or somebody behind another.
        return found + free.take(MOST).map { val head = ScreenRules.headCrop(it.box); Person(head.box.inside(screen.width, screen.height), listOf(head)) }
    }

    private fun bodies(screen: Bitmap, tile: Box): List<Seen> {
        val scale = min(BODY / tile.width, BODY / tile.height)
        val small = drawn(screen, tile, BODY, BODY, (tile.width * scale).roundToInt(), (tile.height * scale).roundToInt())
        val input = planes(small, BODY, BODY) { it.toFloat() }
        return tensor(input, BODY, BODY).use { image ->
            bodies.run(mapOf(bodies.inputNames.first() to image)).use { ScreenRules.people(floats(it.get(0) as OnnxTensor), BODY, scale, tile.left, tile.top) }
        }
    }

    private fun faces(screen: Bitmap): List<Seen> {
        val scale = min(1f, FACE.toFloat() / max(screen.width, screen.height))
        val width = (screen.width * scale).roundToInt()
        val height = (screen.height * scale).roundToInt()
        val fullWidth = (width + 31) / 32 * 32
        val fullHeight = (height + 31) / 32 * 32
        val small = drawn(screen, Box(0f, 0f, screen.width.toFloat(), screen.height.toFloat()), fullWidth, fullHeight, width, height)
        return tensor(planes(small, fullWidth, fullHeight) { it.toFloat() }, fullWidth, fullHeight).use { image ->
            heads.run(mapOf("input" to image)).use { answer ->
                fun of(name: String) = floats(answer.get(name).get() as OnnxTensor)
                intArrayOf(8, 16, 32).flatMap { ScreenRules.faces(of("cls_$it"), of("obj_$it"), of("bbox_$it"), it, fullWidth / it, scale) }
            }
        }
    }

    fun hides(screen: Bitmap, person: Person): Boolean = person.crops.any { crop ->
        val box = crop.box.inside(screen.width, screen.height)
        if (box.width < 2 || box.height < 2) return@any false
        // The whole crop is squeezed into the square, as on the server.
        val small = drawn(screen, box, LOOK, LOOK, LOOK, LOOK)
        val input = planes(small, LOOK, LOOK, blueFirst = false) { it / 127.5f - 1f }
        val seen = tensor(input, LOOK, LOOK).use { image ->
            judge.run(mapOf("pixel_values" to image), setOf("pooler_output")).use { floats(it.get(0) as OnnxTensor) }
        }
        val length = sqrt(seen.sumOf { (it * it).toDouble() }).toFloat()
        val near = FloatArray(texts.size) { t -> var sum = 0f; for (i in 0 until SIZE) sum += texts[t][i] * seen[i]; sum / length }
        val nude = (3 until 3 + NUDE).maxOf { near[it] }
        val ordinary = (3 + NUDE until texts.size).maxOf { near[it] }
        // Below 0.1 no text describes the crop, so the lead means nothing.
        ScreenRules.hides(crop.part, near[0] - max(near[1], near[2]), if (nude < .1f) -1f else nude - ordinary)
    }

    /** A tiny grey copy, to recognise the same picture again. */
    fun look(screen: Bitmap, box: Box, side: Int = 12): IntArray {
        val small = drawn(screen, box.inside(screen.width, screen.height), side * 4, side * 4, side * 4, side * 4)
        small.getPixels(pixels, 0, side * 4, 0, 0, side * 4, side * 4)
        return IntArray(side * side) { cell ->
            var sum = 0
            for (y in 0 until 4) for (x in 0 until 4) {
                val p = pixels[(cell / side * 4 + y) * side * 4 + cell % side * 4 + x]
                sum += Color.red(p) * 3 + Color.green(p) * 6 + Color.blue(p)
            }
            sum / 160
        }
    }

    private fun drawn(screen: Bitmap, from: Box, width: Int, height: Int, usedWidth: Int, usedHeight: Int): Bitmap {
        val to = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        Canvas(to).apply {
            drawColor(Color.rgb(114, 114, 114))
            drawBitmap(screen, Rect(from.left.toInt(), from.top.toInt(), max(from.right.roundToInt(), from.left.toInt() + 1), max(from.bottom.roundToInt(), from.top.toInt() + 1)),
                RectF(0f, 0f, usedWidth.toFloat(), usedHeight.toFloat()), paint)
        }
        return to
    }

    private inline fun planes(picture: Bitmap, width: Int, height: Int, blueFirst: Boolean = true, value: (Int) -> Float): FloatBuffer {
        val size = width * height
        val points = if (size <= pixels.size) pixels else IntArray(size)
        picture.getPixels(points, 0, width, 0, 0, width, height)
        val out = ByteBuffer.allocateDirect(size * 12).order(ByteOrder.nativeOrder()).asFloatBuffer()
        val first = if (blueFirst) 0 else 16
        for (shift in intArrayOf(first, 8, 16 - first)) for (i in 0 until size) out.put(value(points[i] shr shift and 255))
        out.rewind()
        return out
    }

    private fun tensor(values: FloatBuffer, width: Int, height: Int) = OnnxTensor.createTensor(environment, values, longArrayOf(1, 3, height.toLong(), width.toLong()))
    private fun floats(tensor: OnnxTensor) = tensor.floatBuffer.let { FloatArray(it.remaining()).also(it::get) }

    override fun close() { bodies.close(); heads.close(); judge.close() }

    private companion object {
        const val BODY = 416
        const val FACE = 1280
        const val LOOK = 224
        const val SIZE = 768
        const val NUDE = 7
        const val ORDINARY = 19
        const val MOST = 12
    }
}
