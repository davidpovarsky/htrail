package com.davidpovarsky.pureline

import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/** Pure rules of the screen check: no Android and no model, so they are tested on a computer. Pixels of one picture of the screen. */
data class Box(val left: Float, val top: Float, val right: Float, val bottom: Float) {
    val width get() = right - left
    val height get() = bottom - top
    val area get() = max(0f, width) * max(0f, height)

    fun overlap(other: Box): Float =
        max(0f, min(right, other.right) - max(left, other.left)) * max(0f, min(bottom, other.bottom) - max(top, other.top))

    fun alike(other: Box): Float { val both = overlap(other); return if (both == 0f) 0f else both / (area + other.area - both) }
    fun moved(x: Float, y: Float) = Box(left + x, top + y, right + x, bottom + y)
    fun inside(width: Int, height: Int) = Box(max(0f, left), max(0f, top), min(width.toFloat(), right), min(height.toFloat(), bottom))
}

enum class Part { Body, Upper, Head }

data class Seen(val box: Box, val sure: Float)

/** A piece of a person to look at closely, and how clearly it must look like a woman to be hidden. */
data class Crop(val part: Part, val box: Box)

object ScreenRules {
    const val PERSON = 0.3f
    const val FACE = 0.58f

    /** YOLOX: a cell's offset and size for each of the three grids, then the person's score. */
    fun people(output: FloatArray, side: Int, scale: Float, x: Float, y: Float): List<Seen> {
        val columns = 85
        val found = mutableListOf<Seen>()
        var row = 0
        for (stride in intArrayOf(8, 16, 32)) for (v in 0 until side / stride) for (u in 0 until side / stride) {
            val at = row++ * columns
            val sure = output[at + 4] * output[at + 5]
            if (sure < PERSON) continue
            val centerX = (output[at] + u) * stride
            val centerY = (output[at + 1] + v) * stride
            val width = exp(output[at + 2]) * stride
            val height = exp(output[at + 3]) * stride
            found += Seen(Box((centerX - width / 2) / scale + x, (centerY - height / 2) / scale + y, (centerX + width / 2) / scale + x, (centerY + height / 2) / scale + y), sure)
        }
        return found
    }

    /** YuNet: the same three grids, with the class, the object and the box apart. */
    fun faces(kind: FloatArray, thing: FloatArray, box: FloatArray, stride: Int, columns: Int, scale: Float): List<Seen> = kind.indices.mapNotNull { i ->
        val sure = sqrt(kind[i].coerceIn(0f, 1f) * thing[i].coerceIn(0f, 1f))
        if (sure < FACE) return@mapNotNull null
        val centerX = (i % columns + box[i * 4]) * stride
        val centerY = (i / columns + box[i * 4 + 1]) * stride
        val width = exp(box[i * 4 + 2]) * stride
        val height = exp(box[i * 4 + 3]) * stride
        Seen(Box((centerX - width / 2) / scale, (centerY - height / 2) / scale, (centerX + width / 2) / scale, (centerY + height / 2) / scale), sure)
    }

    /** The surest first; the same person seen again, also when a tile cut off a part, is left out. */
    fun once(found: List<Seen>, alike: Float = 0.45f): List<Seen> {
        val kept = mutableListOf<Seen>()
        for (one in found.sortedByDescending { it.sure })
            if (kept.none { it.box.alike(one.box) > alike || it.box.overlap(one.box) > 0.85f * one.box.area }) kept += one
        return kept
    }

    /** Overlapping squares along the longer side: the model shrinks a whole screen so much that small pictures disappear. */
    fun tiles(width: Int, height: Int): List<Box> {
        val side = min(width, height)
        val long = max(width, height)
        val whole = Box(0f, 0f, width.toFloat(), height.toFloat())
        if (long < side * 1.2f) return listOf(whole)
        val count = ((long - side) / (side * 0.75f)).toInt() + 2
        return listOf(whole) + List(count) {
            val from = (long - side).toFloat() * it / (count - 1)
            if (height >= width) Box(0f, from, side.toFloat(), from + side) else Box(from, 0f, from + side, side.toFloat())
        }
    }

    /** The same pieces the server looks at (server/pureline-siglip2/downstream/siglip2_model.py). */
    fun bodyCrops(person: Box): List<Crop> {
        val w = person.width
        val h = person.height
        val body = Crop(Part.Body, Box(person.left - .15f * w, person.top - .2f * h, person.right + .15f * w, person.bottom + .2f * h))
        val upper = Crop(Part.Upper, Box(person.left - .15f * w, person.top - .11f * h, person.right + .15f * w, person.top + .66f * h))
        return if (h > 1.2f * w && min(w, h) >= 64) listOf(body, upper) else listOf(body)
    }

    fun headCrop(face: Box): Crop {
        val x = (face.left + face.right) / 2
        val y = face.top + .3f * face.height
        return Crop(Part.Head, Box(x - .95f * face.width, y - 1.2f * face.height, x + .95f * face.width, y + 1.2f * face.height))
    }

    /** `woman` is its lead over a man and over no person, `nude` the lead over ordinary texts. The server's level "strict". */
    fun hides(part: Part, woman: Float, nude: Float) =
        woman >= when (part) { Part.Body -> .002f; Part.Upper -> .006f; Part.Head -> .015f } || part != Part.Head && nude >= .03f
}

/** What was already decided, so a picture that only moved is not examined again, and a video does not flicker. */
class Memory(private val size: Int = 200) {
    class Known(val look: IntArray, var box: Box, val hide: Boolean, var time: Long)
    private val all = ArrayDeque<Known>()

    fun add(look: IntArray, box: Box, hide: Boolean, now: Long) {
        all.addFirst(Known(look, box, hide, now))
        while (all.size > size) all.removeLast()
    }

    /** The same picture, wherever it is now. */
    fun same(look: IntArray, box: Box, now: Long): Boolean? {
        val known = all.minByOrNull { difference(it.look, look) }?.takeIf { difference(it.look, look) <= SAME } ?: return null
        known.box = box; known.time = now
        return known.hide
    }

    /** The next frame of something that is moving at the same place: keep what was decided until the new frame is examined. */
    fun before(look: IntArray, box: Box, now: Long): Boolean? =
        all.firstOrNull { now - it.time < 2_000 && it.box.alike(box) > .5f && difference(it.look, look) <= MOVING }?.hide

    fun clear() = all.clear()

    companion object {
        const val SAME = 4
        const val MOVING = 28
        fun difference(a: IntArray, b: IntArray): Int { var sum = 0; for (i in a.indices) sum += abs(a[i] - b[i]); return sum / a.size }
    }
}
