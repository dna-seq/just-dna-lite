#!/bin/bash
# Try a built DMG the way a person installs and updates it, on a Mac with no one at it (release 1, condition 2; #53).
#
#   try_installer.sh DMG [LOG_DIR]
#
# Installs the app from the DMG, starts it, waits for the page on port 3007, stops it, writes a marker into its data
# folder and its settings, installs the same DMG over it (the old app replaced, as Finder's Replace does), starts it
# again and checks both markers are still there and that data and settings live outside the bundle (keep_data.sh).
# It does not show what a person sees: Gatekeeper's dialog never appears, since a DMG copied by hdiutil carries no
# quarantine flag. Exit 0 when every check passed; each failure is printed with the start's log tail.
#
# Environment: TRY_APPS_DIR (default /Applications), TRY_START_TIMEOUT seconds per start (default 1800).
# Ports 3000, 3001, 3005 to 3007 and 8000-8010 are cleared after each stop only when CI=true.

set -euo pipefail

DMG="${1:?Usage: try_installer.sh DMG [LOG_DIR]}"
LOGS="${2:-$PWD/try-installer-logs}"
APPS="${TRY_APPS_DIR:-/Applications}"
TIMEOUT="${TRY_START_TIMEOUT:-1800}"
APP="$APPS/JustDNALite.app"
APP_SRC="$APP/Contents/Resources/app"
SUPPORT="$HOME/Library/Application Support/JustDNALite"
MARK="try-installer-$(date +%s)-$$"

if [ "${CI:-}" != true ] && { [ -e "$APP" ] || [ -e "$SUPPORT" ]; }; then
    echo "Refusing: $APP or $SUPPORT already exists, and this script replaces the app and writes into its data." >&2
    echo "Run it on a Mac without Just DNA Lite, or with CI=true where nothing of a person's is at stake." >&2
    exit 2
fi

mkdir -p "$LOGS"
DMG="$(cd "$(dirname "$DMG")" && pwd)/$(basename "$DMG")"

say() { printf '\n== %s\n' "$*"; }
fail() {
    printf '\nFAILED: %s\n' "$*" >&2
    for log in "$LOGS"/start-*.log; do
        [ -f "$log" ] && { printf -- '--- last 60 lines of %s\n' "$log" >&2; tail -n 60 "$log" >&2; }
    done
    exit 1
}

install_app() {
    local mnt
    mnt="$(mktemp -d)"
    hdiutil attach -nobrowse -readonly -mountpoint "$mnt" "$DMG" >/dev/null
    [ -d "$mnt/JustDNALite.app" ] || { hdiutil detach "$mnt" >/dev/null; fail "the DMG holds no JustDNALite.app"; }
    rm -rf "$APP"
    ditto "$mnt/JustDNALite.app" "$APP"
    hdiutil detach "$mnt" >/dev/null
    rmdir "$mnt" 2>/dev/null || true
}

# How many default modules this start has, from the app's own line. It reports and never fails the trial: a store away
# for a moment is no fault of the installer, but it must not pass unseen (issue 66).
report_modules() {
    local n="$1" line have want
    line="$(grep -oE 'Default modules on this computer: [0-9]+ of [0-9]+' "$LOGS/start-$n.log" | tail -n 1 || true)"
    if [ -z "$line" ]; then
        line="the app did not say how many default modules it has"
        have=0 want=1
    else
        have="$(echo "$line" | awk '{print $(NF-2)}')" want="$(echo "$line" | awk '{print $NF}')"
    fi
    echo "start $n: $line"
    if [ "$have" != "$want" ] && [ "${GITHUB_ACTIONS:-}" = true ]; then echo "::warning::start $n: $line"; fi
    if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then echo "- start $n: $line" >>"$GITHUB_STEP_SUMMARY"; fi
}

PID=""
start_app() {
    local n="$1" waited=0 code
    "$APP/Contents/MacOS/just-dna-lite" >"$LOGS/start-$n.log" 2>&1 &
    PID=$!
    while :; do
        if ! kill -0 "$PID" 2>/dev/null; then
            fail "start $n: the app exited before the page answered"
        fi
        code="$(curl -s -o "$LOGS/page-$n.html" -w '%{http_code}' --max-time 10 http://localhost:3007/ || true)"
        if [ "$code" = 200 ] && grep -qi '<html' "$LOGS/page-$n.html"; then
            echo "start $n: the page answered 200 after ${waited}s"
            # The installer brings the interface built. A build that counts as stale is made again on the person's Mac,
            # with a downloaded bun, and the page answers all the same (issue 70).
            grep -q 'UI build is up to date' "$LOGS/start-$n.log" ||
                fail "start $n: the app built its interface on this Mac instead of using the one in the installer"
            report_modules "$n"
            return 0
        fi
        if [ "$waited" -ge "$TIMEOUT" ]; then
            fail "start $n: no page on port 3007 after ${TIMEOUT}s (last answer: ${code:-none})"
        fi
        sleep 10
        waited=$((waited + 10))
    done
}

stop_app() {
    local waited=0
    kill -TERM "$PID" 2>/dev/null || true
    while kill -0 "$PID" 2>/dev/null && [ "$waited" -lt 60 ]; do
        sleep 2
        waited=$((waited + 2))
    done
    kill -KILL "$PID" 2>/dev/null || true
    if [ "${CI:-}" = true ]; then
        for port in 3000 3001 3005 3006 3007 8000 8001 8002 8003 8004 8005 8006 8007 8008 8009 8010; do
            lsof -ti "tcp:$port" -sTCP:LISTEN 2>/dev/null | xargs kill -9 2>/dev/null || true
        done
    fi
    sleep 3
    # The next start must be answered by the next app, never by this one left running.
    if curl -s -o /dev/null --max-time 5 http://localhost:3007/; then
        fail "port 3007 still answers after the app was stopped"
    fi
}

outside_bundle() {
    local name="$1"
    [ -L "$APP_SRC/$name" ] || fail "$name is not linked out of the bundle (keep_data.sh did not run)"
    case "$(readlink "$APP_SRC/$name")" in
        "$SUPPORT/$name") ;;
        *) fail "$name points to $(readlink "$APP_SRC/$name"), not $SUPPORT/$name" ;;
    esac
}

say "1. install $(basename "$DMG") into $APPS"
install_app

say "2. first start"
start_app 1
stop_app
outside_bundle data
outside_bundle .env

say "3. a genome and a setting of the person's"
mkdir -p "$APP_SRC/data"
echo "$MARK" >"$APP_SRC/data/try-installer-marker.txt"
# A person who saved a setting has a .env: the template's defaults plus their line. A .env holding the line alone
# would hide the template's defaults from the second start.
if [ ! -f "$APP_SRC/.env" ]; then
    cat "$APP_SRC/.env.template" >"$APP_SRC/.env"
fi
echo "JUST_DNA_TRY_INSTALLER_MARKER=$MARK" >>"$APP_SRC/.env"

say "4. install the same DMG over it"
install_app
[ -e "$APP_SRC/data" ] && fail "the new bundle already holds data before its first start"

say "5. second start"
start_app 2
stop_app

say "6. what the person had is still there"
outside_bundle data
outside_bundle .env
grep -qx "$MARK" "$APP_SRC/data/try-installer-marker.txt" 2>/dev/null || fail "the data marker is gone"
grep -qx "JUST_DNA_TRY_INSTALLER_MARKER=$MARK" "$APP_SRC/.env" 2>/dev/null || fail "the setting is gone"
for aside in "$SUPPORT"/*.from-app-* "$SUPPORT"/.*.from-app-*; do
    [ -e "$aside" ] && fail "a copy was set aside as $(basename "$aside"): the new bundle came with data of its own"
done

say "7. the previous interface, by the command the release notes give"
(cd "$APP_SRC" && exec ../uv run --frozen python -m just_dna_lite.cli start-old) >"$LOGS/start-old.log" 2>&1 &
PID=$!
waited=0
until curl -s --max-time 10 http://localhost:3000/ | grep -qi '<html'; do
    kill -0 "$PID" 2>/dev/null || { tail -n 80 "$LOGS/start-old.log"; fail "start-old exited before its page answered"; }
    [ "$waited" -lt "$TIMEOUT" ] || { tail -n 80 "$LOGS/start-old.log"; fail "start-old: no page on port 3000 after ${TIMEOUT}s"; }
    sleep 10
    waited=$((waited + 10))
done
echo "start-old: the page answered on port 3000 after ${waited}s"
stop_app

say "passed: installed, started, updated over itself, started again; data and settings kept"
