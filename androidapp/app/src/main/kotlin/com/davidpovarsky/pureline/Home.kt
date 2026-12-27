package com.davidpovarsky.pureline

import androidx.annotation.StringRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class Actions(
    val join: (String) -> Unit = {}, val approve: () -> Unit = {}, val turnOn: () -> Unit = {}, val turnOff: () -> Unit = {},
    val leave: () -> Unit = {}, val vpnSettings: () -> Unit = {}, val certificateSettings: () -> Unit = {},
    /** The apps to choose from; none on an Android that cannot check the screen. */
    val apps: (() -> List<Apps.One>)? = null, val choose: (Set<String>) -> Unit = {}, val screenSettings: () -> Unit = {},
    val unfiltered: suspend () -> AppList? = { null },
    val decide: suspend (UnfilteredApp, Decision) -> Pair<AppList?, Boolean> = { _, _ -> null to false },
    /** Those of the names that are on this device. */
    val installed: (Set<String>) -> Set<String> = { emptySet() },
    val lock: (String) -> Unit = {}, val unlock: (String) -> Unit = {},
)

private val Light = lightColorScheme(
    primary = Color(0xFF1F5C4A), onPrimary = Color.White, background = Color(0xFFF3F3F1), onBackground = Color(0xFF1B1C1B),
    surface = Color(0xFFF3F3F1), onSurface = Color(0xFF1B1C1B), onSurfaceVariant = Color(0xFF5B605D),
    surfaceContainer = Color(0xFFE7E8E5), surfaceContainerHigh = Color(0xFFEDEEEB), secondaryContainer = Color(0xFFCADAD4),
    onSecondaryContainer = Color(0xFF1F5C4A), tertiaryContainer = Color(0xFFEADFCF), tertiary = Color(0xFF8F5200), outline = Color(0xFF757A77),
)
private val Dark = darkColorScheme(
    primary = Color(0xFF73C7A6), onPrimary = Color(0xFF06281C), background = Color(0xFF1B1C1B), onBackground = Color(0xFFEDEEEC),
    surface = Color(0xFF1B1C1B), onSurface = Color(0xFFEDEEEC), onSurfaceVariant = Color(0xFFB0B5B2),
    surfaceContainer = Color(0xFF2A2C2A), surfaceContainerHigh = Color(0xFF2F312F), secondaryContainer = Color(0xFF2E473D),
    onSecondaryContainer = Color(0xFF8FD6B9), tertiaryContainer = Color(0xFF3D3123), tertiary = Color(0xFFF2B45C), outline = Color(0xFF8B908D),
)

@Composable
fun Home(state: State, actions: Actions, dark: Boolean = isSystemInDarkTheme()) = MaterialTheme(if (dark) Dark else Light) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Box(Modifier.safeDrawingPadding().verticalScroll(rememberScrollState()), Alignment.TopCenter) {
            Column(Modifier.widthIn(max = 520.dp).fillMaxWidth().padding(24.dp)) {
                when {
                    // Never the joining screen: this phone may be locked, and its account is only waiting to be read again.
                    state.unreadable -> Sentence.of(state).let { Heading(it.mark, it.title, it.detail) }
                    state.joined -> Member(state, actions)
                    else -> Join(state, actions)
                }
            }
        }
    }
}

@Composable
private fun ColumnScope.Join(state: State, actions: Actions) {
    var code by rememberSaveable { mutableStateOf("") }
    val ready = JoinClient.clean(code).length == 10 && !state.busy
    Heading(Mark.Plus, R.string.join_title, R.string.join_detail)
    OutlinedTextField(
        code, { code = it.take(20) }, Modifier.fillMaxWidth().testTag("code"), enabled = !state.busy, singleLine = true,
        label = { Text(stringResource(R.string.join_code)) },
        textStyle = TextStyle(textDirection = TextDirection.Ltr, fontSize = MaterialTheme.typography.titleLarge.fontSize),
        keyboardOptions = KeyboardOptions(KeyboardCapitalization.Characters, false, KeyboardType.Ascii, ImeAction.Go),
        keyboardActions = KeyboardActions(onGo = { if (ready) actions.join(code) }),
    )
    Spacer(Modifier.height(20.dp))
    Button({ actions.join(code) }, Modifier.fillMaxWidth().heightIn(min = 52.dp), ready) {
        if (state.busy) Waiting() else Text(stringResource(R.string.join_action))
    }
    Trouble(state.problem)
    if (state.leftover) {
        Spacer(Modifier.height(24.dp))
        Card(R.string.leftover_title, R.string.leftover_detail, R.string.leftover_action, true, actions.certificateSettings)
    }
}

@Composable
private fun ColumnScope.Member(state: State, actions: Actions) {
    val sentence = Sentence.of(state)
    var question by rememberSaveable { mutableStateOf<String?>(null) }
    Heading(sentence.mark, sentence.title, sentence.detail)
    if (!state.trusted && !state.removed && state.level != "none" && state.level != "blocked") {
        Card(R.string.approval_title, R.string.approval_detail, R.string.approval_action, !state.busy, actions.approve)
        Spacer(Modifier.height(16.dp))
    }
    Surface(Modifier.fillMaxWidth(), RoundedCornerShape(16.dp), MaterialTheme.colorScheme.surfaceContainer) {
        Row(Modifier.padding(18.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(state.person, style = MaterialTheme.typography.titleMedium)
                Text(stringResource(R.string.person_level), color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Surface(shape = CircleShape, color = MaterialTheme.colorScheme.secondaryContainer) {
                Text(stringResource(Sentence.level(state.level)), Modifier.padding(14.dp, 6.dp), fontWeight = FontWeight.SemiBold)
            }
        }
    }
    Spacer(Modifier.height(16.dp))
    if (state.offersApps && !state.removed && !state.locked && state.level !in listOf("none", "blocked")) {
        Surface({ question = "unfiltered" }, Modifier.fillMaxWidth().testTag("unfiltered"), !state.busy, RoundedCornerShape(16.dp), MaterialTheme.colorScheme.surfaceContainer) {
            Row(Modifier.padding(18.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.unfiltered_title), Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
                Icon(painterResource(R.drawable.arrow_forward), null, Modifier.size(20.dp), MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Spacer(Modifier.height(16.dp))
    }
    val filtered = !state.removed && state.trusted && state.level !in listOf("none", "blocked")
    if (filtered && actions.apps != null) {
        if (state.chosen.isNotEmpty() && !state.checking) {
            Card(R.string.screen_off_title, R.string.screen_off_detail, R.string.approval_action, true) { question = "consent" }
            Spacer(Modifier.height(16.dp))
        }
        Card(
            stringResource(R.string.screen_title),
            if (state.chosen.isEmpty()) stringResource(R.string.screen_detail) else pluralStringResource(R.plurals.screen_chosen, state.chosen.size, state.chosen.size),
            stringResource(R.string.screen_action), !state.busy && !state.locked, urgent = false,
        ) { question = "apps" }
        Spacer(Modifier.height(16.dp))
    }
    Spacer(Modifier.height(8.dp))
    if (!state.removed && state.locked) {
        Text(stringResource(if (state.managed) R.string.lock_on_managed else R.string.lock_on), color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(14.dp))
        FilledTonalButton({ question = "unlock" }, Modifier.fillMaxWidth().heightIn(min = 52.dp), !state.busy) { Text(stringResource(R.string.unlock_action)) }
    } else if (!state.removed) {
        val size = Modifier.fillMaxWidth().heightIn(min = 52.dp)
        when {
            state.busy || state.phase == Phase.Connecting -> FilledTonalButton({}, size, false) { Waiting() }
            // Without filtering there is nothing to warn about.
            state.connected && state.level !in listOf("none", "blocked") -> FilledTonalButton({ question = "off" }, size) { Text(stringResource(R.string.off_action)) }
            state.connected -> FilledTonalButton(actions.turnOff, size) { Text(stringResource(R.string.disconnect_action)) }
            else -> Button(actions.turnOn, size) { Text(stringResource(if (state.phase == Phase.Failed) R.string.retry_action else R.string.on_action)) }
        }
        if (state.connected && state.trusted)
            TextButton({ question = "lock" }, Modifier.fillMaxWidth(), !state.busy) { Text(stringResource(R.string.lock_action)) }
        TextButton(actions.vpnSettings, Modifier.fillMaxWidth()) { Text(stringResource(R.string.always_action)) }
    }
    if (!state.locked) TextButton({ question = "leave" }, Modifier.fillMaxWidth(), !state.busy) { Text(stringResource(R.string.leave_action)) }
    Trouble(state.problem)

    val close = { question = null }
    when (question) {
        "off" -> Ask(R.string.off_question, R.string.off_message, R.string.off_action, close, actions.turnOff)
        "leave" -> Ask(R.string.leave_question, R.string.leave_message, R.string.leave_action, close, actions.leave)
        // Android and Google Play want this explained and agreed to before the accessibility settings.
        "consent" -> Ask(R.string.screen_consent_title, R.string.screen_consent, R.string.screen_consent_action, close, actions.screenSettings)
        "lock" -> AskCode(R.string.lock_question, if (state.managed) R.string.lock_message_managed else R.string.lock_message, R.string.lock_action, true, close, actions.lock)
        "unlock" -> AskCode(R.string.unlock_action, R.string.unlock_message, R.string.unlock_action, false, close, actions.unlock)
        "unfiltered" -> UnfilteredApps(state, actions, close)
        "apps" -> actions.apps?.let { Choose(it, state.chosen, close, actions.choose) }
    }
}

@Composable
private fun Ask(@StringRes title: Int, @StringRes message: Int, @StringRes action: Int, close: () -> Unit, yes: () -> Unit) = AlertDialog(
    close,
    { TextButton({ close(); yes() }) { Text(stringResource(action)) } },
    dismissButton = { TextButton(close) { Text(stringResource(R.string.cancel_action)) } },
    title = { Text(stringResource(title)) },
    text = { Text(stringResource(message), Modifier.verticalScroll(rememberScrollState())) },
)

/** `fresh`: a new code, typed twice, because a mistake would lock everybody out. */
@Composable
private fun AskCode(@StringRes title: Int, @StringRes message: Int, @StringRes action: Int, fresh: Boolean, close: () -> Unit, yes: (String) -> Unit) {
    // Not saveable: a code must not be written to the saved state of the screen.
    var code by remember { mutableStateOf("") }
    var again by remember { mutableStateOf("") }
    val ready = if (fresh) code.length >= CodeLock.SHORTEST && code == again else code.isNotEmpty()
    AlertDialog(
        close,
        { TextButton({ close(); yes(code) }, enabled = ready) { Text(stringResource(action)) } },
        dismissButton = { TextButton(close) { Text(stringResource(R.string.cancel_action)) } },
        title = { Text(stringResource(title)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(stringResource(message))
                Spacer(Modifier.height(16.dp))
                Secret(code, if (fresh) R.string.lock_code else R.string.unlock_code, "lock") { code = it }
                if (fresh) {
                    Spacer(Modifier.height(8.dp))
                    Secret(again, R.string.lock_again, "again") { again = it }
                }
            }
        },
    )
}

@Composable
private fun Secret(value: String, @StringRes label: Int, tag: String, change: (String) -> Unit) = OutlinedTextField(
    value, { change(it.take(CodeLock.LONGEST)) }, Modifier.fillMaxWidth().testTag(tag), singleLine = true, label = { Text(stringResource(label)) },
    visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
)

@Composable
private fun Choose(load: () -> List<Apps.One>, before: Set<String>, close: () -> Unit, save: (Set<String>) -> Unit) {
    var chosen by remember { mutableStateOf(before) }
    val apps by produceState<List<Apps.One>?>(null) { value = withContext(Dispatchers.IO) { load() } }
    Dialog(close, DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(Modifier.safeDrawingPadding().widthIn(max = 520.dp).padding(top = 24.dp)) {
                Text(stringResource(R.string.apps_title), Modifier.padding(horizontal = 24.dp).semantics { heading() }, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(6.dp))
                Text(stringResource(R.string.apps_detail), Modifier.padding(horizontal = 24.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(12.dp))
                val list = apps
                if (list == null) Box(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) { Waiting() }
                else LazyColumn(Modifier.weight(1f).testTag("apps")) {
                    items(list, { it.id }) { app ->
                        val on = app.id in chosen
                        Row(
                            Modifier.fillMaxWidth().toggleable(on, role = Role.Checkbox) { chosen = if (it) chosen + app.id else chosen - app.id }.padding(24.dp, 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Image(app.icon.asImageBitmap(), null, Modifier.size(40.dp))
                            Text(app.name, Modifier.weight(1f).padding(horizontal = 16.dp), style = MaterialTheme.typography.bodyLarge)
                            Checkbox(on, null)
                        }
                    }
                }
                Row(Modifier.fillMaxWidth().padding(24.dp, 12.dp), Arrangement.spacedBy(12.dp)) {
                    TextButton(close, Modifier.weight(1f)) { Text(stringResource(R.string.cancel_action)) }
                    // An app that was removed from the phone meanwhile leaves the choice too.
                    Button({ close(); save(chosen intersect list.orEmpty().map { it.id }.toSet()) }, Modifier.weight(1f), list != null) { Text(stringResource(R.string.apps_save)) }
                }
            }
        }
    }
}

@Composable
private fun Heading(mark: Mark, @StringRes title: Int, @StringRes detail: Int) {
    val colors = MaterialTheme.colorScheme
    val (back, front) = when (mark) {
        Mark.On -> colors.primary to colors.onPrimary
        Mark.Attention -> colors.tertiaryContainer to colors.tertiary
        Mark.Off -> colors.surfaceContainer to colors.onSurfaceVariant
        Mark.Wait, Mark.Plus -> colors.secondaryContainer to colors.onSecondaryContainer
    }
    Spacer(Modifier.height(24.dp))
    Box(Modifier.size(80.dp).background(back, CircleShape), Alignment.Center) {
        if (mark == Mark.Wait) CircularProgressIndicator(Modifier.size(32.dp), front, 3.dp) else Icon(
            painterResource(when (mark) {
                Mark.On -> R.drawable.mark_on
                Mark.Attention -> R.drawable.mark_attention
                Mark.Plus -> R.drawable.mark_plus
                else -> R.drawable.mark_off
            }), null, Modifier.size(40.dp), front,
        )
    }
    Spacer(Modifier.height(24.dp))
    // Read aloud when it changes, because the person may be waiting for it.
    Column(Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
        Text(stringResource(title), Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.SemiBold)
        // Empty when the title already says everything.
        val more = stringResource(detail)
        if (more.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            Text(more, color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyLarge)
        }
    }
    Spacer(Modifier.height(28.dp))
}

@Composable
private fun Card(@StringRes title: Int, @StringRes detail: Int, @StringRes action: Int, enabled: Boolean, onClick: () -> Unit) =
    Card(stringResource(title), stringResource(detail), stringResource(action), enabled, urgent = true, onClick)

/** `urgent`: something is missing until the person does it. */
@Composable
private fun Card(title: String, detail: String, action: String, enabled: Boolean, urgent: Boolean, onClick: () -> Unit) = Surface(
    Modifier.fillMaxWidth(), RoundedCornerShape(16.dp),
    if (urgent) MaterialTheme.colorScheme.tertiaryContainer else MaterialTheme.colorScheme.surfaceContainer, MaterialTheme.colorScheme.onSurface,
) {
    Column(Modifier.padding(18.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium)
        Spacer(Modifier.height(4.dp))
        Text(detail, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(14.dp))
        if (urgent) Button(onClick, enabled = enabled) { Text(action) } else FilledTonalButton(onClick, enabled = enabled) { Text(action) }
    }
}

@Composable
private fun Trouble(problem: Problem?) {
    if (problem == null) return
    Spacer(Modifier.height(16.dp))
    Text(stringResource(problem.text), Modifier.semantics { liveRegion = LiveRegionMode.Assertive }, color = MaterialTheme.colorScheme.tertiary)
}

@Composable internal fun Waiting() = CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
