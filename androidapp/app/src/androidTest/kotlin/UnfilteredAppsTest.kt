package com.davidpovarsky.pureline

import android.app.LocaleManager
import android.graphics.Bitmap
import android.os.LocaleList
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.BeforeClass
import org.junit.Rule
import org.junit.Test

/** The list of apps that cannot be filtered, in Hebrew: what it shows and what a choice passes on. */
class UnfilteredAppsTest {
    @get:Rule val rule = createAndroidComposeRule<ComponentActivity>()

    @Test fun choosing() {
        fun app(id: String, he: String, en: String, choice: String? = null, managed: Boolean = false, packages: Set<String> = emptySet()) =
            UnfilteredApp(id, mapOf("he" to he, "en" to en), choice, managed, packages)
        val instagram = app("instagram", "אינסטגרם", "Instagram", packages = setOf("here"))
        val list = AppList(listOf(instagram, app("facebook", "פייסבוק", "Facebook"), app("whatsapp", "וואטסאפ", "WhatsApp", "open"),
            app("telegram", "טלגרם", "Telegram", "block"), app("maccabi", "מכבי", "Maccabi", "open", true)), true)
        val decided = mutableListOf<Pair<String, Decision>>()
        val on = State(joined = true, phase = Phase.On, trusted = true, person = "דנה", level = "high", offersApps = true)
        rule.setContent {
            Home(on, Actions(apps = { emptyList() }, unfiltered = { list }, installed = { it intersect setOf("here") },
                decide = { app, decision -> decided += app.id to decision; list.copy(apps = list.apps.map { if (it.id == app.id) it.copy(choice = "block") else it }) to true }), false)
        }
        picture("unfiltered-row")
        rule.onNodeWithTag("unfiltered").performScrollTo().performClick()
        rule.waitUntil { rule.onAllNodesWithText("צריך לבחור").fetchSemanticsNodes().isNotEmpty() }
        picture("unfiltered-list")
        rule.onNodeWithText("אינסטגרם").performClick()
        rule.onNodeWithText("לפתוח עם בדיקת מסך").assertExists()
        rule.waitForIdle()
        picture("unfiltered-sheet")
        rule.onNodeWithText("לחסום").performClick()
        rule.waitForIdle()
        assertEquals(listOf("instagram" to Decision.Block), decided)
        rule.onNodeWithText("פייסבוק").performClick() // not on this phone, so no screen check for it
        rule.onNodeWithText("לפתוח בלי סינון").assertExists()
        rule.onNodeWithText("לפתוח עם בדיקת מסך").assertDoesNotExist()
        rule.onNodeWithText("לפתוח בלי סינון").performClick()
        rule.waitForIdle()
        assertEquals("facebook" to Decision.Open, decided.last())
        rule.onNodeWithTag("unfiltered-search").performTextInput("tele")
        rule.onNodeWithText("טלגרם").assertExists()
        rule.onNodeWithText("וואטסאפ").assertDoesNotExist()
    }

    private fun picture(name: String) {
        rule.waitForIdle()
        Thread.sleep(700) // the whole screen, with its windows, and those move in
        val folder = File(rule.activity.getExternalFilesDir(null), "pictures").apply { mkdirs() }
        File(folder, "$name.png").outputStream().use { InstrumentationRegistry.getInstrumentation().uiAutomation.takeScreenshot().compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    companion object {
        private fun language(tags: String) {
            InstrumentationRegistry.getInstrumentation().targetContext.getSystemService(LocaleManager::class.java).applicationLocales = LocaleList.forLanguageTags(tags)
        }
        @BeforeClass @JvmStatic fun hebrew() = language("he")
        @AfterClass @JvmStatic fun back() = language("")
    }
}
