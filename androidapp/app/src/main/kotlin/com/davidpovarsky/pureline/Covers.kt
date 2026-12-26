package com.davidpovarsky.pureline

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import android.view.View

/** Without a blur it hides everything until the first look. */
class Cover(val box: Box, val blur: Bitmap?)

/** One transparent layer over the whole screen, with the covers of each window. Touches go through it. */
class Covers(context: Context) : View(context) {
    private class Shown(val place: Rect, val covers: List<Cover>, val unseeable: Boolean, var x: Float = 0f, var y: Float = 0f)

    private val shown = mutableMapOf<Int, Shown>()
    private val blurred = Paint(Paint.FILTER_BITMAP_FLAG)
    private val plain = Paint().apply { color = context.getColor(R.color.cover) }
    private val words = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = context.getColor(R.color.cover_text)
        textSize = 18 * resources.displayMetrics.density * resources.configuration.fontScale
    }

    init { importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO }

    fun keep(windows: List<Int>) { if (shown.keys.retainAll(windows.toSet())) invalidate() }
    fun show(window: Int, place: Rect, covers: List<Cover>, unseeable: Boolean) { shown[window] = Shown(place, covers, unseeable); invalidate() }
    fun move(window: Int, x: Float, y: Float) { shown[window]?.let { it.x += x; it.y += y; invalidate() } }

    override fun onDraw(canvas: Canvas) {
        val origin = IntArray(2).also(::getLocationOnScreen)
        for (one in shown.values) {
            canvas.save()
            canvas.translate((one.place.left - origin[0]).toFloat(), (one.place.top - origin[1]).toFloat())
            canvas.clipRect(0, 0, one.place.width(), one.place.height())
            for (cover in one.covers) {
                val box = if (cover.blur == null) cover.box else cover.box.moved(one.x, one.y)
                val to = RectF(box.left, box.top, box.right, box.bottom)
                canvas.drawRect(to, plain)
                cover.blur?.let { canvas.drawBitmap(it, null, to, blurred) }
            }
            if (one.unseeable) unseeable(canvas, one.place)
            canvas.restore()
        }
    }

    /** The app forbids looking at this screen, so nobody can say what is on it. */
    private fun unseeable(canvas: Canvas, place: Rect) {
        canvas.drawRect(0f, 0f, place.width().toFloat(), place.height().toFloat(), plain)
        val text = context.getString(R.string.screen_unseeable)
        val lines = StaticLayout.Builder.obtain(text, 0, text.length, words, (place.width() * .8f).toInt().coerceAtLeast(1))
            .setAlignment(Layout.Alignment.ALIGN_CENTER).build()
        canvas.translate(place.width() * .1f, (place.height() - lines.height) / 2f)
        lines.draw(canvas)
    }

    companion object {
        /** Six by six points are colours only, the look of the filter in the browser. */
        fun over(screen: Bitmap, person: Box): Cover {
            val box = Box(person.left - .1f * person.width, person.top - .15f * person.height, person.right + .1f * person.width, person.bottom + .1f * person.height)
                .inside(screen.width, screen.height)
            val left = box.left.toInt().coerceIn(0, screen.width - 1)
            val top = box.top.toInt().coerceIn(0, screen.height - 1)
            val piece = Bitmap.createBitmap(screen, left, top, box.width.toInt().coerceIn(1, screen.width - left), box.height.toInt().coerceIn(1, screen.height - top))
            // In two steps: straight to six points would pick single pixels.
            var small = piece
            while (small.width > 12 && small.height > 12) small = Bitmap.createScaledBitmap(small, small.width / 2, small.height / 2, true)
            return Cover(box, Bitmap.createScaledBitmap(small, 6, 6, true))
        }
    }
}
