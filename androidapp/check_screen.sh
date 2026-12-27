#!/usr/bin/env bash
# The screen check, the way around the filter and the lock, on a throwaway emulator (google_apis image), against the real join service on
# this computer with a stand-in for its tunnel. So the tunnel carries nothing, and whatever loads went around it. No live server.
# Needs the installed debug build and test package. Usage: check_screen.sh OUTPUT_FOLDER FOLDER_WITH_PICTURES
set -uo pipefail
. "$(dirname "$0")/checks.sh"
HERE=$(cd "$(dirname "$0")" && pwd); PICTURES=$2; WORK=$(mktemp -d); S=com.davidpovarsky.pureline.test
SAMPLE=$S/com.davidpovarsky.pureline.sample.Pictures; FILES=/sdcard/Android/data/$S/files; PAGE=https://www.wikipedia.org/
measure() { ask measure | sed -n "s/.*$1=\([a-z0-9]*\).*/\1/p"; }
# within SECONDS COMMAND...: yes once it succeeds, otherwise what the phone says.
within() { local n=$1; shift; for _ in $(seq "$n"); do "$@" && { echo yes; return; }; sleep 1; done; ask measure; }
is() { [ "$(measure "$1")" = "$2" ]; }
looked() { [ "$(measure looks)" -ge "$1" ]; }
sample() { adb shell am start -W -n $SAMPLE "$@" >/dev/null; }
answered() { r=$(adb logcat -d -s PurelineSample | sed -n "s/.*$1 //p" | tr -d '\r'); [ -n "$r" ]; }
page() { adb logcat -c; sample --es page $PAGE --es name "$1"; within 25 answered "$1" >/dev/null; answered "$1"; echo "$r"; }
# A program that was never chosen.
other() { adb shell "(printf 'HEAD / HTTP/1.0\r\n\r\n'; sleep 4) | su shell nc -w 6 1.1.1.1 80" 2>&1 | grep -q ^HTTP && echo yes || echo no; }
logs() { adb logcat -d | grep -E "AndroidRuntime: |Pureline *:|ANR in com.davidpovarsky" | tail -"$1" | cut -c1-200; }
covered() { python3 "$HERE/check_covers.py" "$OUT/screen-$1.png" "$PICTURES/$1.jpg"; }

adb root >/dev/null; adb wait-for-device
adb shell appops set $P ACTIVATE_VPN allow
adb shell settings put global hide_error_dialogs 1 # the slow emulator covers the pictures with "System UI is not responding"
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=Pureline check" -addext basicConstraints=critical,CA:TRUE -keyout "$WORK/key.pem" -out "$WORK/ca.pem" 2>/dev/null
python3 "$HERE/../macapp/Tests/join_service.py" "$WORK/ca.pem" "$WORK/ready.json" 18080 >"$WORK/service.txt" 2>&1 & SERVICE=$!
trap 'kill $SERVICE 2>/dev/null' EXIT
within 20 test -s "$WORK/ready.json" >/dev/null
CODE=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['codes'][0])" "$WORK/ready.json")
adb reverse tcp:18080 tcp:18080
adb shell settings put global pureline_join http://127.0.0.1:18080
adb shell mkdir -p $FILES; adb push "$PICTURES/." $FILES/ >/dev/null; adb shell chmod -R 777 $FILES

adb shell am start -W -n $P/.MainActivity >/dev/null
check "another app has internet before joining" "$(page before)" 200
check "and so has a program" "$(other)" yes
joined=$(ask join "$CODE"); echo "     $joined"
check joined "$(has "$joined" "joined=true level=high.*problem=null")" yes
check "another app has none beside the tunnel" "$(page inside)" none
ask choose $S >/dev/null
check "a chosen app stays inside until the screen check runs" "$(page chosen)" none
adb shell settings put secure enabled_accessibility_services $P/$P.ScreenCheck; adb shell settings put secure accessibility_enabled 1
check "engine loaded" "$(within 60 is running true)" yes
sleep 3
check "now it goes around" "$(page around)" 200
check "and only it" "$(other)" no

for kind in woman man place; do
  before=$(measure looks)
  sample --es pictures $kind.jpg
  within 40 looked $((before + 2)) >/dev/null; sleep 4
  photo screen-$kind; echo "     $kind: $(ask measure)"
done
echo "     memory: $(adb shell dumpsys meminfo $P | grep 'TOTAL PSS' | tr -s ' ')"
check "woman covered" "$(covered woman)" covered
check "man shown" "$(covered man)" shown
check "place shown" "$(covered place)" shown
sample --es pictures place.jpg,woman.jpg,man.jpg; sleep 8; photo screen-list
adb shell input swipe 500 1700 500 900 300; sleep 8; photo screen-scrolled; echo "     scrolled: $(ask measure)"
sample --ez secure true --es pictures woman.jpg; sleep 5; photo screen-secure
logs 20

adb shell settings put secure enabled_accessibility_services '""'
check "engine stopped" "$(within 20 is running false)" yes
sleep 3
check "the chosen app is inside again" "$(page again)" none
check "the others too" "$(other)" no

# A phone managed by Pureline from the start: the approval is silent and the lock holds. Last, because it cannot be undone here.
approved() { [ "$(adb shell ls /data/misc/user/0/cacerts-added 2>/dev/null | wc -l)" -ge 1 ]; }
echo "     $(adb shell dpm set-device-owner $P/.Administrator 2>&1 | tr "\n" " " | cut -c1-300)"
adb shell input keyevent HOME; sleep 1; adb shell am start -W -n $P/.MainActivity >/dev/null; sleep 5
echo "     $(ask on)"
check "approval without a person" "$(within 15 approved)" yes
logs 20
check "device owner cannot be removed" "$(has "$(adb uninstall $P 2>&1)" Failure)" yes
# Locking turns off debugging, including adb reverse. Use the emulator's alias for this machine's loopback.
adb shell settings put global pureline_join http://10.0.2.2:18080
python3 - "$OUT/screen-locked.png" "$S" "$P" <<'END' || BAD=1
import socket, subprocess, sys
from pathlib import Path

with socket.create_server(("127.0.0.1", 18081)) as server:
    server.settimeout(160)
    test = subprocess.Popen(["adb", "shell", "am", "instrument", "-w", "-e", "managed", "yes",
                             "-e", "class", sys.argv[3] + ".ManagedTest",
                             sys.argv[2] + "/androidx.test.runner.AndroidJUnitRunner"])
    with server.accept()[0] as client:
        client.settimeout(15)
        picture = client.makefile("rb").read()
    if not picture.startswith(b"\x89PNG") or not picture.endswith(b"IEND\xaeB`\x82"):
        sys.exit("Managed test failed: " + repr(picture[:100]))
    Path(sys.argv[1]).write_bytes(picture)
    print("ok   managed restrictions, wrong code, release by code and by account removal")
END
exit $BAD
