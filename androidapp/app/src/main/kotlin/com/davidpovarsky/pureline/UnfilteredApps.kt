package com.davidpovarsky.pureline

import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.launch

/** The colour of an app's letter follows from its id, the same on every system (docs/PLATFORM_APPS.md). */
private val Colours = listOf(0xFFC13584, 0xFF1668D6, 0xFF1A7F45, 0xFF0F7F66, 0xFF4B6FD6, 0xFFB4232A, 0xFF8A5A00, 0xFF6B4FB3).map(::Color)

/** The apps that cannot be filtered, and what to do with each. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun UnfilteredApps(state: State, actions: Actions, close: () -> Unit) {
    var list by remember { mutableStateOf<AppList?>(null) }
    var waiting by remember { mutableStateOf(true) }
    var saving by remember { mutableStateOf(false) }
    var notSaved by remember { mutableStateOf(false) }
    var search by rememberSaveable { mutableStateOf("") }
    var asked by rememberSaveable { mutableStateOf<String?>(null) }
    var again by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(again) { waiting = true; list = actions.unfiltered(); waiting = false }

    Dialog(close, DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Box(Modifier.safeDrawingPadding(), Alignment.TopCenter) {
                LazyColumn(Modifier.widthIn(max = 520.dp).fillMaxSize().testTag("unfiltered-list"), contentPadding = PaddingValues(16.dp, 8.dp, 16.dp, 24.dp)) {
                    item {
                        IconButton(close) { Icon(painterResource(R.drawable.arrow_back), stringResource(R.string.back_action)) }
                        Text(stringResource(R.string.unfiltered_title), Modifier.padding(8.dp, 8.dp, 8.dp, 0.dp).semantics { heading() },
                            style = MaterialTheme.typography.headlineMedium)
                    }
                    val found = list
                    if (waiting) item { Box(Modifier.fillMaxWidth().padding(48.dp), Alignment.Center) { Waiting() } }
                    else if (found == null) item {
                        Column(Modifier.padding(8.dp, 24.dp)) {
                            Text(stringResource(R.string.unfiltered_failed), color = MaterialTheme.colorScheme.tertiary)
                            Spacer(Modifier.height(14.dp))
                            FilledTonalButton({ again++ }) { Text(stringResource(R.string.retry_action)) }
                        }
                    } else {
                        val wanted = search.trim()
                        val (open, chosen) = found.apps.filter { app -> (app.names.values + app.id).any { it.contains(wanted, ignoreCase = true) } }.partition { it.choice == null }
                        item {
                            val note = stringResource(R.string.unfiltered_note)
                            val until = stringResource(if (found.blocked) R.string.unfiltered_until_blocked else R.string.unfiltered_until_today)
                            Text(if (found.apps.any { it.choice == null }) "$note $until" else note, Modifier.padding(8.dp, 6.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                            OutlinedTextField(search, { search = it }, Modifier.fillMaxWidth().padding(vertical = 8.dp).testTag("unfiltered-search"), singleLine = true,
                                label = { Text(stringResource(R.string.unfiltered_search)) }, shape = RoundedCornerShape(16.dp))
                            if (notSaved) Text(stringResource(R.string.unfiltered_not_saved), Modifier.padding(8.dp).semantics { liveRegion = LiveRegionMode.Assertive }, color = MaterialTheme.colorScheme.tertiary)
                            if (open.isEmpty() && chosen.isEmpty()) Text(stringResource(R.string.unfiltered_nothing), Modifier.padding(8.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        group(R.string.unfiltered_to_choose, open, state, !saving) { asked = it.id }
                        group(R.string.unfiltered_chosen, chosen, state, !saving) { asked = it.id }
                    }
                }
            }
            val app = list?.apps?.find { it.id == asked }
            if (app != null) Sheet(app, state, actions, { asked = null }) { decision ->
                asked = null
                notSaved = false
                saving = true
                scope.launch {
                    val (now, kept) = actions.decide(app, decision)
                    if (now != null) list = now
                    notSaved = !kept
                    saving = false
                }
            }
        }
    }
}

private fun LazyListScope.group(@StringRes title: Int, apps: List<UnfilteredApp>, state: State, enabled: Boolean, ask: (UnfilteredApp) -> Unit) {
    if (apps.isEmpty()) return
    item(title) {
        Text(stringResource(title), Modifier.padding(8.dp, 16.dp, 8.dp, 8.dp).semantics { heading() },
            color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.titleSmall)
    }
    itemsIndexed(apps, { _, app -> app.id }) { index, app ->
        val (top, bottom) = (if (index == 0) 16.dp else 0.dp) to (if (index == apps.lastIndex) 16.dp else 0.dp)
        Surface(Modifier.fillMaxWidth().clickable(enabled && !app.managed, role = Role.Button) { ask(app) },
            RoundedCornerShape(top, top, bottom, bottom), MaterialTheme.colorScheme.surfaceContainer) {
            Column {
                Row(Modifier.heightIn(min = 56.dp).padding(14.dp, 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Letter(app, 34.dp)
                    Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
                        Text(app.name(), style = MaterialTheme.typography.bodyLarge)
                        if (app.managed) Text(stringResource(R.string.unfiltered_managed), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
                    }
                    Tag(app, state)
                    if (!app.managed) Icon(painterResource(R.drawable.arrow_down), null, Modifier.padding(start = 8.dp).size(18.dp), MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (index != apps.lastIndex) HorizontalDivider(Modifier.padding(start = 60.dp), color = MaterialTheme.colorScheme.outline.copy(alpha = .25f))
            }
        }
    }
}

@Composable private fun UnfilteredApp.name() = names[if (LocalConfiguration.current.locales[0].language in listOf("he", "iw")) "he" else "en"] ?: names["en"] ?: id

/** With the screen check the app is blocked on the server and goes around the tunnel here. */
private fun UnfilteredApp.checked(state: State) = choice != "open" && packages.any(state.chosen::contains)

@Composable
private fun Letter(app: UnfilteredApp, size: Dp) = Box(
    // The name stands beside it, so a screen reader skips it.
    Modifier.size(size).background(Colours[app.id.toByteArray().sumOf { it.toInt() } % Colours.size], RoundedCornerShape(10.dp)).clearAndSetSemantics { },
    Alignment.Center,
) { Text(app.name().take(1).uppercase(), color = Color.White, fontWeight = FontWeight.Bold) }

@Composable
private fun Tag(app: UnfilteredApp, state: State) {
    val dark = MaterialTheme.colorScheme.background.luminance() < .5f
    val (text, back, front) = when {
        app.checked(state) -> Triple(R.string.unfiltered_checked, if (dark) 0xFF174630 else 0xFFBFE6CF, if (dark) 0xFF93E0B6 else 0xFF0F5134)
        app.choice == "open" -> Triple(R.string.level_none, if (dark) 0xFF3A3D40 else 0xFFE1E4E6, if (dark) 0xFFD3D7DA else 0xFF454B50)
        app.choice == "block" -> Triple(R.string.level_blocked, if (dark) 0xFF54211D else 0xFFF9D3CF, if (dark) 0xFFFFB0A8 else 0xFF8E1F17)
        else -> Triple(R.string.unfiltered_undecided, if (dark) 0xFF4F3511 else 0xFFFBE3C4, if (dark) 0xFFFFCE8F else 0xFF7A4300)
    }
    Surface(shape = CircleShape, color = Color(back), contentColor = Color(front)) {
        Text(stringResource(text), Modifier.padding(11.dp, 4.dp), fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.labelMedium)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Sheet(app: UnfilteredApp, state: State, actions: Actions, close: () -> Unit, decide: (Decision) -> Unit) {
    // The screen check can cover only an app that is on this device.
    val here = remember(app) { if (actions.apps == null) emptySet() else actions.installed(app.packages) }
    val now = when { app.checked(state) -> Decision.Screen; app.choice == "open" -> Decision.Open; app.choice == "block" -> Decision.Block; else -> null }
    ModalBottomSheet(close, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = MaterialTheme.colorScheme.surfaceContainerHigh) {
        Column(Modifier.verticalScroll(rememberScrollState()).padding(bottom = 24.dp).selectableGroup()) {
            Row(Modifier.padding(24.dp, 0.dp, 24.dp, 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Letter(app, 40.dp)
                Text(app.name(), Modifier.padding(start = 14.dp).semantics { heading() }, style = MaterialTheme.typography.titleLarge)
            }
            for ((decision, title, detail) in listOf(
                Triple(Decision.Block, R.string.unfiltered_block, null),
                Triple(Decision.Screen, R.string.unfiltered_screen, R.string.unfiltered_screen_detail),
                Triple(Decision.Open, R.string.unfiltered_open, null),
            )) {
                if (decision == Decision.Screen && here.isEmpty()) continue
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 60.dp).selectable(now == decision, role = Role.RadioButton) { if (now == decision) close() else decide(decision) }.padding(24.dp, 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    RadioButton(now == decision, null)
                    Column(Modifier.padding(start = 18.dp)) {
                        Text(stringResource(title), style = MaterialTheme.typography.bodyLarge)
                        if (detail != null) Text(stringResource(detail), color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
        }
    }
}
