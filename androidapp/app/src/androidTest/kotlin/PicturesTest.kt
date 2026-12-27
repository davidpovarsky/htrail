package com.davidpovarsky.pureline

import android.content.res.Configuration
import android.graphics.Bitmap
import android.os.LocaleList
import androidx.activity.ComponentActivity
import androidx.compose.runtime.*
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.unit.LayoutDirection
import java.io.File
import java.util.Locale
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

/** Every state on screen, in both languages. The pictures are for people to look at. */
class PicturesTest {
    @get:Rule val rule = createAndroidComposeRule<ComponentActivity>()

    @Test fun all() {
        val on = State(joined = true, phase = Phase.On, trusted = true, person = "דנה", level = "high", offersApps = true)
        val apps = Apps(rule.activity).all()
        assertTrue(apps.isNotEmpty() && apps.none { it.id == "com.android.chrome" || it.id == rule.activity.packageName })
        val states = mapOf(
            "join" to State(), "bad" to State(problem = Problem.BadCode), "leftover" to State(leftover = true),
            "on" to on, "off" to on.copy(phase = Phase.Off), "approval" to on.copy(trusted = false), "unconfirmed" to on.copy(phase = Phase.Unconfirmed),
            "unfiltered" to on.copy(level = "none"), "blocked" to on.copy(level = "blocked"), "removed" to on.copy(removed = true),
            "locked" to on.copy(locked = true, chosen = setOf("a", "b"), checking = true), "locked-managed" to on.copy(locked = true, managed = true),
            "unreadable" to State(locked = true, unreadable = true), "check-off" to on.copy(chosen = setOf("a")),
        )
        var shown by mutableStateOf(Triple(State(), "iw", false))
        rule.setContent {
            val (state, language, dark) = shown
            val base = LocalContext.current
            val configuration = Configuration(LocalConfiguration.current).apply { setLocales(LocaleList(Locale.forLanguageTag(language))) }
            val context = remember(language) { base.createConfigurationContext(configuration) }
            CompositionLocalProvider(
                LocalContext provides context, LocalConfiguration provides configuration, LocalResources provides context.resources,
                LocalLayoutDirection provides if (language == "iw") LayoutDirection.Rtl else LayoutDirection.Ltr,
            ) { key(shown) { Home(state, Actions(apps = { apps }), dark) } }
        }
        val folder = File(rule.activity.getExternalFilesDir(null), "pictures").apply { mkdirs() }
        for ((name, state) in states) for (language in listOf("iw", "en")) for (dark in listOf(false, true)) {
            shown = Triple(state, language, dark)
            rule.waitForIdle()
            val picture = rule.onRoot().captureToImage().asAndroidBitmap()
            File(folder, "$name-$language-${if (dark) "dark" else "light"}.png").outputStream().use { picture.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
    }
}
