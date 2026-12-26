package com.davidpovarsky.pureline

import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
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
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.unit.dp

class Actions(
    val join: (String) -> Unit = {}, val approve: () -> Unit = {}, val turnOn: () -> Unit = {}, val turnOff: () -> Unit = {},
    val leave: () -> Unit = {}, val vpnSettings: () -> Unit = {}, val certificateSettings: () -> Unit = {},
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
                if (state.joined) Member(state, actions) else Join(state, actions)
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
    Spacer(Modifier.height(24.dp))
    if (!state.removed) {
        val size = Modifier.fillMaxWidth().heightIn(min = 52.dp)
        when {
            state.busy || state.phase == Phase.Connecting -> FilledTonalButton({}, size, false) { Waiting() }
            // Without filtering there is nothing to warn about.
            state.connected && state.level !in listOf("none", "blocked") -> FilledTonalButton({ question = "off" }, size) { Text(stringResource(R.string.off_action)) }
            state.connected -> FilledTonalButton(actions.turnOff, size) { Text(stringResource(R.string.disconnect_action)) }
            else -> Button(actions.turnOn, size) { Text(stringResource(if (state.phase == Phase.Failed) R.string.retry_action else R.string.on_action)) }
        }
        TextButton(actions.vpnSettings, Modifier.fillMaxWidth()) { Text(stringResource(R.string.always_action)) }
    }
    TextButton({ question = "leave" }, Modifier.fillMaxWidth(), !state.busy) { Text(stringResource(R.string.leave_action)) }
    Trouble(state.problem)

    question?.let { asked ->
        val off = asked == "off"
        AlertDialog(
            { question = null },
            { TextButton({ question = null; if (off) actions.turnOff() else actions.leave() }) { Text(stringResource(if (off) R.string.off_action else R.string.leave_action)) } },
            dismissButton = { TextButton({ question = null }) { Text(stringResource(R.string.cancel_action)) } },
            title = { Text(stringResource(if (off) R.string.off_question else R.string.leave_question)) },
            text = { Text(stringResource(if (off) R.string.off_message else R.string.leave_message)) },
        )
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
        Spacer(Modifier.height(6.dp))
        Text(stringResource(detail), color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyLarge)
    }
    Spacer(Modifier.height(28.dp))
}

@Composable
private fun Card(@StringRes title: Int, @StringRes detail: Int, @StringRes action: Int, enabled: Boolean, onClick: () -> Unit) =
    Surface(Modifier.fillMaxWidth(), RoundedCornerShape(16.dp), MaterialTheme.colorScheme.tertiaryContainer, MaterialTheme.colorScheme.onSurface) {
        Column(Modifier.padding(18.dp)) {
            Text(stringResource(title), style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(4.dp))
            Text(stringResource(detail), color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(14.dp))
            Button(onClick, enabled = enabled) { Text(stringResource(action)) }
        }
    }

@Composable
private fun Trouble(problem: Problem?) {
    if (problem == null) return
    Spacer(Modifier.height(16.dp))
    Text(stringResource(problem.text), Modifier.semantics { liveRegion = LiveRegionMode.Assertive }, color = MaterialTheme.colorScheme.tertiary)
}

@Composable private fun Waiting() = CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
