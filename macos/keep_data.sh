#!/bin/bash
# Keep the user's data outside the app bundle, so replacing the app keeps it (#53).
#
#   keep_data.sh APP_DIR SUPPORT_DIR
#
# The app writes its data where it runs, `APP_DIR/data` and `APP_DIR/.env` (inside JustDNALite.app). Replacing the
# app deleted them. Each is moved to SUPPORT_DIR (~/Library/Application Support/JustDNALite) and linked back, so the
# code finds it where it always looked. A copy in the bundle while SUPPORT_DIR already holds one (a newer app given
# an older app's data) is set aside beside it under a dated name, never merged and never deleted. Runs at every
# launch; a second run changes nothing.

set -e

APP_DIR="$1"
SUPPORT_DIR="$2"
mkdir -p "$SUPPORT_DIR"

keep() {
    local name="$1" kind="$2"
    local inside="$APP_DIR/$name" outside="$SUPPORT_DIR/$name"
    if [ -e "$inside" ] && [ ! -L "$inside" ]; then
        if [ -e "$outside" ]; then
            mv "$inside" "$SUPPORT_DIR/$name.from-app-$(date +%Y%m%d-%H%M%S)"
        else
            mv "$inside" "$outside"
        fi
    fi
    if [ "$kind" = dir ]; then
        mkdir -p "$outside"
    fi
    if [ ! -L "$inside" ]; then
        ln -s "$outside" "$inside"
    fi
}

keep data dir
keep .env file
