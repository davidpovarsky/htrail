#!/usr/bin/env bash
# One real run on a throwaway emulator (google_apis image): join, approve, filter, turn off, leave.
# Never on a phone people use: it works Settings as root. Needs an installed debug build.
# Usage: check_live.sh OUTPUT_FOLDER, with the one-time code in CODE.
set -uo pipefail
P=com.davidpovarsky.pureline; OUT=$1; BAD=0
[ -n "${CI:-}" ] || { echo "Only for a throwaway CI machine."; exit 1; }
[[ $(adb get-serialno) == emulator-* ]] || { echo "Not an emulator."; exit 1; }
ask() { adb shell "am broadcast -n $P/.AskReceiver --es do $1 ${2:+--es value '$2'}" | sed -n 's/.*data="\(.*\)"/\1/p'; }
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "BAD  $1: $2"; BAD=1; fi; }
until_is() { local s=""; for _ in $(seq 15); do s=$(ask state); [[ $s == "$1 "* ]] && { echo yes; return; }; sleep 2; done; echo "$s"; }
photo() { adb exec-out screencap -p > "$OUT/live-$1.png"; }
# Taps what a person would tap, by its text.
tap() {
  for _ in 1 2 3 4 5; do
    adb shell uiautomator dump /data/local/tmp/ui.xml >/dev/null 2>&1; adb pull -q /data/local/tmp/ui.xml /tmp/ui.xml >/dev/null 2>&1
    at=$(python3 - "$1" <<'E'
import re, sys, xml.etree.ElementTree as X
for n in X.parse("/tmp/ui.xml").iter("node"):
    if sys.argv[1].lower() in (n.get("text", "").lower(), n.get("content-desc", "").lower()):
        a, b, c, d = map(int, re.findall(r"\d+", n.get("bounds"))); print((a + c) // 2, (b + d) // 2); break
E
)
    [ -n "$at" ] && { adb shell input tap $at; sleep 3; return 0; }; sleep 2
  done
  echo "     nothing to tap: $1"; return 1
}
WIKI=https://en.wikipedia.org/wiki/Torah
MONA=https://upload.wikimedia.org/wikipedia/commons/thumb/e/ec/Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg/250px-Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg

adb root >/dev/null; adb wait-for-device
adb shell appops set $P ACTIVATE_VPN allow
adb shell am start -W -n $P/.MainActivity >/dev/null
check "page before joining" "$(ask ordinary $WIKI)" "200 null"
joined=$(ask join "$CODE"); echo "     $joined"
check joined "$(grep -o 'joined=true level=high.*null' <<<"$joined")" "joined=true level=high leftover=false problem=null"
check "asks for approval" "$(until_is Approval)" yes
photo approval
check "page, everything through the tunnel" "$(ask approved $WIKI)" "200 null"
check "picture blurred" "$(ask approved "$MONA")" "200 blur"
check "IPv6 goes into the tunnel too" "$(adb shell ip -6 route get 2001:db8::1 uid 10200 2>&1 | grep -o 'dev tun')" "dev tun"

# The approval as a person does it: Settings, the warning, and the file this app saved.
tap "Go to Settings"; photo settings
adb shell am start -W -n 'com.android.settings/.security.InstallCaCertificateWarning' >/dev/null; sleep 2; photo warning
tap "Install anyway"; photo files
tap Pureline.crt; photo installed
adb shell am start -W -n $P/.MainActivity >/dev/null
check on "$(until_is On)" yes
photo on
check "most apps still refuse the certificate" "$(ask ordinary $WIKI)" "refused"

adb shell 'echo "chrome --disable-fre --no-default-browser-check --no-first-run" > /data/local/tmp/chrome-command-line; am set-debug-app --persistent com.android.chrome'
adb shell am start -W -a android.intent.action.VIEW -d https://en.wikipedia.org/wiki/Mona_Lisa com.android.chrome >/dev/null; sleep 14; photo chrome
adb shell am start -W -n $P/.MainActivity >/dev/null

check "protected file" "$(adb shell "grep -cE 'PrivateKey|token' /data/data/$P/no_backup/membership" | tr -d '\r')" 0
echo "     $(ask off)"; check off "$(until_is Off)" yes
check "direct when off" "$(ask ordinary "$MONA")" "200 null"
echo "     $(ask on)"; check "on again" "$(until_is On)" yes
left=$(ask leave); echo "     $left"
check left "$(grep -o 'joined=false.*problem=null' <<<"$left")" "joined=false level= leftover=true problem=null"
photo left
adb logcat -d | grep -E "Pureline|AndroidRuntime: |ActivityManager: (ANR|Killing).*pureline|BroadcastQueue.*pureline" | tail -25 | cut -c1-240
exit $BAD
