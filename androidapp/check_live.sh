#!/usr/bin/env bash
# One real run on a throwaway emulator (google_apis image): join, filter, turn off, leave.
# Never on a phone people use: it approves the filter's certificate as root. Needs an installed debug build.
# Usage: check_live.sh OUTPUT_FOLDER, with the one-time code in CODE.
set -uo pipefail
P=com.davidpovarsky.pureline; OUT=$1; BAD=0
[ -n "${CI:-}" ] || { echo "Only for a throwaway CI machine."; exit 1; }
[[ $(adb get-serialno) == emulator-* ]] || { echo "Not an emulator."; exit 1; }
ask() { adb shell am broadcast --receiver-foreground -n $P/.AskReceiver --es do "$1" ${2:+--es code "$2"} | sed -n 's/.*data="\(.*\)"/\1/p'; }
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "BAD  $1: $2"; BAD=1; fi; }
until_is() { local s; for _ in $(seq 15); do s=$(ask state); [[ $s == "$1 "* ]] && { echo yes; return; }; sleep 2; done; echo "$s"; }
page() { adb shell "curl -s --max-time 40 $3 -o /dev/null -D - -w 'code=%{http_code}' '$1'" | tr -d '\r' | grep -iE '^x-local-image-filter|^code=' | sed 's/.*[=: ]//' | sort | paste -sd' '; }
WIKI=https://en.wikipedia.org/wiki/Torah
MONA=https://upload.wikimedia.org/wikipedia/commons/thumb/e/ec/Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg/250px-Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg
CA="--cacert /data/local/tmp/check.pem"

adb root >/dev/null; adb wait-for-device
adb shell appops set $P ACTIVATE_VPN allow
adb shell am start -W -n $P/.MainActivity >/dev/null
check "page before joining" "$(page $WIKI '' '')" 200
joined=$(ask join "$CODE")
check joined "$(grep -o 'joined=true level=high' <<<"$joined")" "joined=true level=high"; echo "     $joined"
check "asks for approval" "$(until_is Approval)" yes
adb exec-out screencap -p > "$OUT/live-approval.png"
adb shell cp /data/data/$P/files/check.pem /data/local/tmp/check.pem
adb shell chmod 644 /data/local/tmp/check.pem
adb pull -q /data/local/tmp/check.pem /tmp/check.pem >/dev/null
check "page not trusted yet" "$(page $WIKI '' '')" 000
check "page, everything through the tunnel" "$(page $WIKI '' "$CA")" 200
check "picture blurred" "$(page "$MONA" '' "$CA")" "200 blur"
# The same place and rights as an approval made in Settings.
HASH=$(openssl x509 -subject_hash_old -noout -in /tmp/check.pem); D=/data/misc/user/0/cacerts-added
adb shell "mkdir -p $D && cp /data/local/tmp/check.pem $D/$HASH.0 && chown -R system:system $D && chmod 755 $D && chmod 644 $D/$HASH.0 && restorecon -R $D"
check on "$(until_is On)" yes
adb exec-out screencap -p > "$OUT/live-on.png"
check "IPv6 does not go around" "$(adb shell "curl -6 -s --max-time 8 -o /dev/null -w '%{http_code}' https://ipv6.google.com" | tr -d '\r')" 000
check "private files" "$(adb shell "run-as $P cat no_backup/membership" | grep -cE 'PrivateKey|token')" 0
adb shell "am start -W -a android.intent.action.VIEW -d https://en.wikipedia.org/wiki/Mona_Lisa" >/dev/null; sleep 14
adb exec-out screencap -p > "$OUT/live-chrome.png"
adb shell am start -W -n $P/.MainActivity >/dev/null
ask off >/dev/null; check off "$(until_is Off)" yes
check "direct when off" "$(page "$MONA" '' '')" 200
ask on >/dev/null; check "on again" "$(until_is On)" yes
left=$(ask leave); echo "     $left"
check left "$(grep -o 'joined=false.*problem=null' <<<"$left")" "joined=false level= leftover=true problem=null"
adb shell rm "$D/$HASH.0"
check "old approval noticed as gone" "$(ask state | grep -o leftover=false)" leftover=false
adb logcat -d -s Pureline:* AndroidRuntime:E | tail -20
exit $BAD
