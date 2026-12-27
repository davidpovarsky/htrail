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

## Choosing a phone

- **Ordinary.** Install Pureline, open it and enter a fresh joining code. Approve the VPN and certificate.
  A lock asks for the code in Pureline. Settings can still stop the VPN or remove the app.
- **Managed.** This option needs a Pureline setup QR. It is not available yet. Plan for a new or erased phone
  with Android 10–16 and a setup wizard that supports QR enrollment. Back up first. Make sure the family can
  unlock the phone and sign in to its Google Account after a reset.

1. On the very first welcome screen, tap the same spot six times. Scan the Pureline QR from another screen.
   Connect to Wi-Fi when asked. Check that Android names Pureline as the manager before agreeing.
2. Finish Android setup. If the wizard leaves you on the home screen, open Pureline. Enter the usual one-time
   joining code and approve the VPN. The QR only sets up management. It carries no family account or lock code.
3. Once filtering is connected and approved, choose **Lock with a code** and type a separate code twice.
   Until then Pureline sets no filtering restrictions. Android still identifies the phone as managed, protects
   its manager from removal and lets Pureline approve its filtering certificate.
4. **Unlock** with the code. After five wrong attempts wait one minute. Later waits double up to one hour.
   If you forgot the code, remove the phone from the family account. Keep the phone online with the correct
   date and open Pureline so it can confirm removal even during a wait. Then finish leaving on the phone.
   If saving fails, free space and keep Pureline open for a retry. If both copies are unreadable, restart
   and reopen Pureline. Neither code nor account can be checked until a copy can be read.
5. To return to an ordinary phone, unlock, back up and factory reset from Settings. Skip the QR on the next setup.
   While locked, Settings reset is blocked. As a last resort the manufacturer's recovery reset still erases the
   phone, including Pureline, management and all local data. Android [may require the old screen lock or a previously
   synced Google Account](https://support.google.com/android/answer/9459346). Remove any old phone entry from the family account.

## Preparing the QR

With the Android SDK Build Tools directory on PATH, run
`python3 provisioning.py /path/to/signed.apk https://example.invalid/Pureline.apk` with the actual APK and
its direct public HTTPS address. Encode the printed JSON as a QR locally. The tool verifies the APK with
`apksigner`, checks the package with `aapt2` and reads the signing certificate digest. It never uploads or downloads.
Keep the same signing key for updates. No distribution key or download address has been chosen.

Run `python3 -B -m unittest test_provisioning` here. The CI emulator is already set up. It appoints the device owner
with `dpm` and checks both releases, using the emulator host network because locking can disconnect adb.
On a spare physical phone still check the six taps and scan, Wi-Fi, download and signature verification, management
consent, mode and compliance results, system apps and automatic opening of Join. Check manufacturer Settings, restart,
normal emergency dialer access, updates and recovery before distribution. Never make a test call to an emergency number.

## What Android does not allow

- On an ordinary phone an app cannot offer its certificate. The person installs it in Settings, and only the person can remove it.
- Most apps do not accept a certificate a person installed; Chrome does. Such an app does not load through the filter, only around it with
  the screen check. A picture there can appear for a moment, and a screen the app forbids to look at is covered completely.
- For an app installed outside Google Play, Android first wants "Allow restricted settings" in its app info before the screen check can be turned on.
- The lock covers the managed user. Start with one user and no other profiles. It does not protect against erasing the phone.
- After a restart filtering comes back only with Android's own "Always-on VPN"; "Block connections without VPN" closes the gaps,
  but it also cuts off the apps chosen for the screen check.

The approval was made on Android 16 with the file this app saves: Settings, the warning, `Pureline.crt`; other makers' menus differ.

## Signing

A release build is signed when `PURELINE_KEYSTORE` and `PURELINE_KEYSTORE_PASSWORD` are set (alias `pureline`); `PURELINE_BUILD` is its number,
higher each time. The key must never change: Android accepts an update only with the same one. Not chosen yet: the key, and Google Play or a direct download.
