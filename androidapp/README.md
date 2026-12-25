# Pureline for Android

Kotlin and Compose with Android's own Material design, over WireGuard's official library. Android 10 and newer.
What it must do is in `docs/PLATFORM_APPS.md`. Pictures are filtered on the server; the device only sends its traffic there.
Apps that refuse the certificate are the exception: the person chooses them, they go around the tunnel, and the phone covers their pictures.

- `Device.kt`: membership and connection. `JoinClient.kt`: the join service. `Health.kt`: the filter's own answer.
- `AndroidParts.kt`: tunnel, protected storage, certificate. `Sentence.kt`: the sentence on screen. `Home.kt`: the screens.
- `ScreenCheck.kt`: looks at the chosen apps, an accessibility service, Android 14 and newer. `Eye.kt`: the detection models.
  `ScreenRules.kt`: what is a person and what is hidden. `Covers.kt`: the covers on the screen.
- `Lock.kt`: the code. `Managed.kt`: a phone set up from the start as managed by Pureline, where the lock really holds.

Before a build: `models.py` downloads the detection models (about 115 MB, not in Git) and explains what it needs.

Tests: `./gradlew testDebugUnitTest`; they start the real join service with Python (`PURELINE_PYTHON` when `python3` is not it).
The rest runs on the throwaway emulator of `.github/workflows/pureline-android.yml`: pictures of every state;
`check_screen.sh`, the screen check, the way around the filter and the lock; and `check_live.sh`, a real connection with all of the
emulator's traffic, only when the commit message has `[live]`; it needs a fresh join code in the secret `PURELINE_JOIN_CODE`.

## What Android does not allow

- An app cannot offer its certificate. The person installs it in Settings, and only the person can remove it.
- Most apps do not accept a certificate a person installed; Chrome does. Such an app does not load through the filter, only around it with
  the screen check. A picture there can appear for a moment, and a screen the app forbids to look at is covered completely.
- For an app installed outside Google Play, Android first wants "Allow restricted settings" in its app info before the screen check can be turned on.
- On an ordinary phone the VPN can be stopped and the app removed in Settings, whatever the lock says. `Managed.kt` closes this, but only on a
  phone set up for it before it has any account.
- After a restart filtering comes back only with Android's own "Always-on VPN"; "Block connections without VPN" closes the gaps,
  but it also cuts off the apps chosen for the screen check.

The approval was made on Android 16 with the file this app saves: Settings, the warning, `Pureline.crt`; other makers' menus differ.

## Signing

A release build is signed when `PURELINE_KEYSTORE` and `PURELINE_KEYSTORE_PASSWORD` are set (alias `pureline`); `PURELINE_BUILD` is its number,
higher each time. The key must never change: Android accepts an update only with the same one. Not chosen yet: the key, and Google Play or a direct download.
