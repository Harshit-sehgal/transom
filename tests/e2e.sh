#!/usr/bin/env bash
# End to end with the real Wine runtime on a virtual X display (Xvfb :96): install a small free program as --portable
# (PuTTY's 64-bit putty.exe) and from an .msi (7-Zip), start each, find its window, stop it, remove it. Also looks at
# the sandbox from inside. Updates are tested in tests/test_transom.py (they need a server).
#
#   tests/e2e.sh                      needs: Xvfb, xwininfo, curl, bwrap, and the Wine runtime in $TRANSOM_E2E_RUNTIME
#                                     (default ~/code/transom-build/runtime, only read)
#
# Downloads go to ~/code/transom-test/dl and are kept. It never touches ~/.local/share/{winapp,transom}, ~/.wine or the menu.
set -uo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
root=${TRANSOM_E2E_DIR:-$HOME/code/transom-test/e2e}
dl=${TRANSOM_E2E_DL:-$HOME/code/transom-test/dl}
runtime=${TRANSOM_E2E_RUNTIME:-$HOME/code/transom-build/runtime}
display=:96
pass=0; fail=0; started_xvfb=

ok()   { pass=$((pass + 1)); printf 'ok    %s\n' "$1"; }
bad()  { fail=$((fail + 1)); printf 'FAIL  %s\n' "$1"; }
check(){ local what=$1; shift; if "$@"; then ok "$what"; else bad "$what"; fi; }
need() { command -v "$1" >/dev/null || { echo "e2e: $1 is missing"; exit 2; }; }
for t in Xvfb xwininfo curl bwrap python3; do need "$t"; done
[ -x "$runtime/bin/wine" ] || { echo "e2e: no Wine runtime in $runtime"; exit 2; }

rm -rf "$root"; mkdir -p "$root/home" "$root/menu" "$root/run" "$dl"
ln -s "$runtime" "$root/home/runtime"
export TRANSOM_HOME=$root/home TRANSOM_MENU=$root/menu XDG_RUNTIME_DIR=$root/run DISPLAY=$display
unset XAUTHORITY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS
T=$here/transom

cleanup() {
  "$T" stop putty >/dev/null 2>&1; "$T" stop 7zip >/dev/null 2>&1
  [ -n "$started_xvfb" ] && kill "$started_xvfb" 2>/dev/null
  rm -rf "$root"
}
trap cleanup EXIT

if [ ! -e /tmp/.X11-unix/X96 ]; then
  Xvfb $display -screen 0 1280x800x24 -nolisten tcp 2>/dev/null & started_xvfb=$!
  for _ in $(seq 50); do [ -e /tmp/.X11-unix/X96 ] && break; sleep 0.1; done
fi
[ -e /tmp/.X11-unix/X96 ] || { echo "e2e: Xvfb $display did not start"; exit 2; }

get() {   # name url
  [ -s "$dl/$1" ] || curl -fsSL --max-time 180 -o "$dl/$1" "$2" || { echo "e2e: cannot download $2"; exit 2; }
}
get putty.exe https://the.earth.li/~sgtatham/putty/latest/w64/putty.exe
get 7z2606-x64.msi https://www.7-zip.org/a/7z2606-x64.msi

window() {   # NAME-PATTERN: wait for a window whose title matches
  for _ in $(seq 60); do
    xwininfo -display $display -root -tree 2>/dev/null | grep -qi "$1" && return 0
    sleep 1
  done
  return 1
}

echo "== doctor"
"$T" doctor >"$root/doctor.txt" 2>&1; check "doctor passes" test $? -eq 0 || cat "$root/doctor.txt"

echo "== PuTTY, portable"
"$T" install --portable "$dl/putty.exe" --name putty >"$root/install-putty.txt" 2>&1
check "install putty" test $? -eq 0 || cat "$root/install-putty.txt"
check "menu entry" test -f "$root/menu/transom-putty.putty.desktop"
check "list shows it" bash -c "'$T' list | grep -q '^putty'"
"$T" run putty >"$root/run-putty.txt" 2>&1 &
runpid=$!
check "putty window appears" window 'PuTTY'
"$T" stop putty
check "putty stops" bash -c "for _ in \$(seq 20); do kill -0 $runpid 2>/dev/null || exit 0; sleep 0.5; done; exit 1"
check "its window is gone" bash -c "! xwininfo -display $display -root -tree | grep -qi 'PuTTY'"
echo "== the sandbox, from inside (a second sandbox of the same app, as exec starts one when none is open)"
canary=$HOME/.transom-e2e-canary; echo secret > "$canary"; trap 'rm -f "$canary"; cleanup' EXIT
"$T" exec putty cmd /c "dir Z:\\usr" >"$root/usr-listing.txt" 2>&1
check "wine's cmd runs in the sandbox (control)" grep -q 'Directory of Z:.usr' "$root/usr-listing.txt"
"$T" exec putty cmd /c "type Z:$(printf '%s' "$canary" | tr / '\\')" >"$root/canary.txt" 2>&1
check "a file in the user's home folder cannot be read" bash -c "! grep -q secret '$root/canary.txt'"
rm -f "$canary"
"$T" logs putty >/dev/null; check "logs works" test $? -eq 0
"$T" remove putty --yes >/dev/null 2>&1
check "putty removed" test ! -e "$root/home/apps/putty"
check "menu entry removed" test ! -e "$root/menu/transom-putty.putty.desktop"

echo "== 7-Zip, from an .msi"
"$T" install "$dl/7z2606-x64.msi" --name 7zip -- /qn >"$root/install-7zip.txt" 2>&1
check "install 7zip" test $? -eq 0 || tail -5 "$root/install-7zip.txt"
"$T" run 7zip >"$root/run-7zip.txt" 2>&1 &
runpid=$!
check "7-zip window appears" window '7-Zip'
"$T" stop 7zip
check "7-zip stops" bash -c "for _ in \$(seq 20); do kill -0 $runpid 2>/dev/null || exit 0; sleep 0.5; done; exit 1"
"$T" remove 7zip --yes >/dev/null 2>&1
check "7zip removed" test ! -e "$root/home/apps/7zip"

echo
echo "passed $pass, failed $fail"
[ "$fail" -eq 0 ]
