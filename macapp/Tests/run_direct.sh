#!/bin/zsh
# Runs the Mac tests where nobody is signed in to the screen: Xcode's test service is missing there, so xcodebuild cannot.
# Build first (xcodebuild build-for-testing). Usage: run_direct.sh DERIVED_DATA [PYTHON]. Pictures: /tmp/pureline-mac-shots.
set -e
here=${0:A:h}; app=$1/Build/Products/Debug/Pureline.app; python=${2:-python3}; join=/tmp/pureline-join-test.json
[ -d "$app" ] || { echo "no built app in $1"; exit 2; }
[ -e $join ] && { echo "another run is using $join"; exit 2; }
work=$(mktemp -d); copy=$work/Pureline.app; lib=$(xcode-select -p)/Platforms/MacOSX.platform/Developer
cp -Rc "$app" $copy; cp $here/DirectRunner.swift.txt $work/main.swift; mkdir -p /tmp/pureline-mac-shots
swiftc $work/main.swift -o $copy/Contents/MacOS/Pureline -F $lib/Library/Frameworks -I $lib/usr/lib -L $lib/usr/lib -framework Testing \
  -Xlinker -rpath -Xlinker $lib/Library/Frameworks -Xlinker -rpath -Xlinker $lib/usr/lib -Xlinker -rpath -Xlinker @executable_path
codesign -f -s - $copy/Contents/MacOS/Pureline 2>/dev/null
openssl req -x509 -newkey rsa:2048 -nodes -keyout /dev/null -out $work/ca.pem -days 2 -subj "/CN=Pureline test" 2>/dev/null
$python -B $here/join_service.py $work/ca.pem > $work/service.log 2>&1 & service=$!
trap "kill $service 2>/dev/null; rm -rf $join $work" EXIT
for n in {1..30}; do [ -s $join ] && break; sleep 1; done
[ -s $join ] || { echo "the join service did not start"; exit 1; }
export DYLD_FRAMEWORK_PATH=$lib/Library/Frameworks:$lib/Library/PrivateFrameworks DYLD_LIBRARY_PATH=$lib/usr/lib
$copy/Contents/MacOS/Pureline -AppleLanguages "(he)" > $work/log 2>&1 || { cat $work/log; exit 1; }
grep -vE 'started\.$' $work/log
# An empty run also ends with 0, so the summary line must be there.
grep -q "Test run with .* passed" $work/log
