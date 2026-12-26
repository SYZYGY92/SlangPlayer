#!/bin/sh
# HELP: Play web audio streams and local music
# ICON: slangplayer
# GRID: SlangPlayer

. /opt/muos/script/var/func.sh

echo app >/tmp/act_go

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
export STREAMS_OWNER=$$
export STREAMS_RUN=/tmp/slangplayer
export XDG_RUNTIME_DIR="/var/run"
export PIPEWIRE_RUNTIME_DIR="/var/run"

mkdir -p "$APP_DIR/data" "$STREAMS_RUN"
LOG="$APP_DIR/data/launch.log"
echo "SlangPlayer: $(date)" >"$LOG"

finish() {
    trap - EXIT INT TERM
    pkill -f "slangplayer/mpv.sock" 2>/dev/null
    sh "$APP_DIR/system/screen.sh" on "$STREAMS_RUN"
    sh "$APP_DIR/system/keep_awake.sh" off "$STREAMS_OWNER" "$STREAMS_RUN"
    unset SDL_ASSERT SDL_HQ_SCALER SDL_ROTATION SDL_BLITTER_DISABLED
    sync
}

pkill -f "slangplayer/mpv.sock" 2>/dev/null
trap finish EXIT
trap 'exit 1' INT TERM

command -v SETUP_SDL_ENVIRONMENT >/dev/null && SETUP_SDL_ENVIRONMENT
command -v SET_VAR >/dev/null && SET_VAR "system" "foreground_process" "python3"

python3 "$APP_DIR/main.py" >>"$LOG" 2>&1
echo "closed, code $?" >>"$LOG"
