#!/bin/sh
# Turns the backlight off and on again while music keeps playing.
# Usage: screen.sh on|off STATE_FOLDER

. /opt/muos/script/var/func.sh

SAVED="$2/backlight"
DEBUG=/sys/kernel/debug/dispdbg

is_number() { case "$1" in "" | *[!0-9]*) return 1 ;; esac; }

set_light() {
    if command -v DISPLAY_WRITE >/dev/null; then
        DISPLAY_WRITE disp0 setbl "$1"
    elif [ -e "$DEBUG/start" ]; then
        echo lcd0 >"$DEBUG/name"
        echo setbl >"$DEBUG/command"
        echo "$1" >"$DEBUG/param"
        echo 1 >"$DEBUG/start"
    else
        return 1
    fi
}

case "$1" in
    off)
        [ -f "$SAVED" ] && exit 0
        if command -v IS_HANDHELD_MODE >/dev/null; then IS_HANDHELD_MODE || exit 0; fi
        NOW=""
        command -v DISPLAY_READ >/dev/null && NOW="$(DISPLAY_READ disp0 getbl)"
        is_number "$NOW" && [ "$NOW" -gt 0 ] || NOW=100
        echo "$NOW" >"$SAVED"
        set_light 0
        ;;
    on)
        [ -f "$SAVED" ] || exit 0
        LEVEL="$(GET_VAR "config" "settings/general/brightness")"
        is_number "$LEVEL" && [ "$LEVEL" -gt 0 ] || LEVEL="$(cat "$SAVED")"
        set_light "$LEVEL"
        rm -f "$SAVED"
        ;;
esac
exit 0
