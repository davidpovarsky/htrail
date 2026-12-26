# Pureline for Android

Kotlin and Compose with Android's own Material design, over WireGuard's official library. Android 10 and newer.
What it must do is in `docs/PLATFORM_APPS.md`. Pictures are filtered on the server; the device only sends its traffic there.

- `Device.kt`: membership and connection. `JoinClient.kt`: the join service. `Health.kt`: the filter's own answer.
- `AndroidParts.kt`: tunnel, protected storage, certificate. `Sentence.kt`: the sentence on screen. `Home.kt`: the screens.

Tests: `./gradlew testDebugUnitTest`; they start the real join service with Python (`PURELINE_PYTHON` when `python3` is not it).
The rest runs on the throwaway emulator of `.github/workflows/pureline-android.yml`: pictures of every state, and
`check_live.sh`, a real connection with all of the emulator's traffic.

## What Android does not allow

- An app cannot offer its certificate. The person installs it in Settings, and only the person can remove it.
- Most apps do not accept a certificate a person installed; Chrome does. Such an app does not load through the filter unless the
  server passes its addresses unfiltered. Nothing was opened for this, and it needs a decision.
- After a restart filtering comes back only with Android's own "Always-on VPN"; "Block connections without VPN" closes the gaps.

The approval was made on Android 16 with the file this app saves: Settings, the warning, `Pureline.crt`; other makers' menus differ.

Not done yet: signing and Google Play, and a lock against turning filtering off.
