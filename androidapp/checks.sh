# What check_live.sh and check_screen.sh share. Only for a throwaway emulator: they work Settings as root.
P=com.davidpovarsky.pureline; OUT=$1; BAD=0
[ -n "${CI:-}" ] || { echo "Only for a throwaway CI machine."; exit 1; }
[[ $(adb get-serialno) == emulator-* ]] || { echo "Not an emulator."; exit 1; }
ask() { adb shell "am broadcast -n $P/.AskReceiver --es do $1 ${2:+--es value '$2'}" | sed -n 's/.*data="\(.*\)"/\1/p'; }
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "BAD  $1: $2"; BAD=1; fi; }
photo() { adb exec-out screencap -p > "$OUT/$1.png"; }
has() { if grep -q -- "$2" <<<"$1"; then echo yes; else echo "$1"; fi; }
