package com.davidpovarsky.pureline

import kotlin.math.ln
import org.junit.Assert.*
import org.junit.Test

class ScreenRulesTest {
    @Test fun `a person is found at the right place of the screen`() {
        val side = 416
        val output = FloatArray((52 * 52 + 26 * 26 + 13 * 13) * 85)
        val at = (52 * 52 + 3 * 26 + 5) * 85 // the second grid, column 5, row 3
        floatArrayOf(.5f, .5f, ln(4f), ln(8f), .9f, .9f).copyInto(output, at)
        val found = ScreenRules.people(output, side, scale = .5f, x = 0f, y = 100f).single()
        assertEquals(Box(112f, 84f, 240f, 340f), found.box)
        assertEquals(.81f, found.sure, .001f)
    }

    @Test fun `tiles cover the whole screen and overlap`() {
        for ((w, h) in listOf(1080 to 2400, 2400 to 1080, 1080 to 1100, 1600 to 2560)) {
            val tiles = ScreenRules.tiles(w, h)
            assertEquals(Box(0f, 0f, w.toFloat(), h.toFloat()), tiles[0])
            val rest = tiles.drop(1)
            if (rest.isEmpty()) continue
            fun Box.from() = if (h > w) top else left
            fun Box.to() = if (h > w) bottom else right
            assertEquals(0f, rest.first().from(), .1f)
            assertEquals(maxOf(w, h).toFloat(), rest.last().to(), .1f)
            rest.zipWithNext { a, b -> assertTrue(b.from() <= a.to() - minOf(w, h) * .2f) }
        }
    }

    @Test fun `the same person is counted once`() {
        val whole = Seen(Box(0f, 0f, 100f, 200f), .9f)
        assertEquals(listOf(whole), ScreenRules.once(listOf(Seen(Box(5f, 5f, 100f, 195f), .5f), whole, Seen(Box(10f, 10f, 60f, 90f), .4f))))
        assertEquals(2, ScreenRules.once(listOf(whole, Seen(Box(90f, 0f, 190f, 200f), .5f))).size)
    }

    @Test fun `margins are the strict level of the server`() {
        assertTrue(ScreenRules.hides(Part.Body, .002f, -1f))
        assertFalse(ScreenRules.hides(Part.Upper, .005f, -1f))
        assertFalse(ScreenRules.hides(Part.Head, .014f, 1f)) // nudity is not judged by a head
        assertTrue(ScreenRules.hides(Part.Body, -1f, .03f))
    }

    @Test fun `a decision follows its picture, and a new one is not guessed from an old one`() {
        val memory = Memory()
        val here = Box(0f, 0f, 100f, 100f)
        val picture = IntArray(144) { it }
        memory.add(picture, here, true, 0)
        assertEquals(true, memory.same(picture, here.moved(0f, 500f), 10)) // scrolled
        val next = IntArray(144) { it + 15 }
        assertNull(memory.same(next, here.moved(0f, 500f), 20))
        assertEquals(true, memory.before(next, here.moved(0f, 510f), 20)) // the next frame of a video
        assertNull(memory.before(next, here, 20)) // another place
        assertNull(memory.before(next, here.moved(0f, 510f), 5_000)) // long ago
        assertNull(memory.before(IntArray(144) { 255 - it }, here.moved(0f, 500f), 20)) // another picture
    }
}
