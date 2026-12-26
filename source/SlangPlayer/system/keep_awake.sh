#!/bin/sh
# Keeps muOS from dimming or sleeping while a video plays in Pocket Browser.
# Usage: keep_awake.sh on|off LAUNCHER_PID STATE_FOLDER
#
# Current muOS reads two small files that name a running program. Older versions
# only look for certain program names, so there a tiny helper borrows one.

RUN="${RUN_DIR:-/run/muos}"
MUOS="${MUOS_DIR:-/opt/muos}"
OWNER="$2"
HELPER="$3/awake_helper.pid"

stop_helper() {
    [ -f "$HELPER" ] || return 0
    kill "$(cat "$HELPER")" 2>/dev/null
    rm -f "$HELPER"
}

case "$1" in
    on)
        for f in idle_game_inhibit idle_sleep_inhibit; do
            echo "$OWNER" >"$RUN/$f" 2>/dev/null
        done
        if ! grep -q idle_game_inhibit "$MUOS"/frontend/module/muhotkey "$MUOS"/frontend/daemon/muhotkey \
            "$MUOS"/frontend/muhotkey "$MUOS"/bin/muhotkey 2>/dev/null; then
            if [ ! -f "$HELPER" ] || ! kill -0 "$(cat "$HELPER")" 2>/dev/null; then
                python3 "$(dirname "$0")/awake_helper.py" "$OWNER" >/dev/null 2>&1 &
                echo $! >"$HELPER"
            fi
        fi
        ;;
    off)
        for f in idle_game_inhibit idle_sleep_inhibit; do
            [ "$(cat "$RUN/$f" 2>/dev/null)" = "$OWNER" ] && rm -f "$RUN/$f"
        done
        stop_helper
        ;;
esac
exit 0
