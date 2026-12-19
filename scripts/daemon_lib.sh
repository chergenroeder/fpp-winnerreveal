#!/bin/bash
# Shared daemon start/stop for the plugin's lifecycle scripts (sourced, not run).
#
# The daemon is found by its command line, so nothing needs a PID file: that
# also finds one the web UI's Start button launched. FPP runs these scripts as
# root; run as another user they cannot signal a root daemon, so stopping
# reports failure rather than letting the caller start a second daemon beside it.

WR_PLUGIN_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
WR_DAEMON="$WR_PLUGIN_DIR/winnerreveal.py"

# FPP's scripts/common sets MEDIADIR, LOGDIR and the rest, so a relocated
# media folder works. It isn't written for `set -eu`, which our install
# script uses, so relax those while it loads. (Off an FPP box, e.g. on a
# development machine, there is no common: fall back to the default paths.)
: "${FPPDIR:=/opt/fpp}"
if [ -f "${FPPDIR}/scripts/common" ]; then
    _wr_flags=$-
    set +eu
    . "${FPPDIR}/scripts/common"
    case $_wr_flags in *e*) set -e ;; esac
    case $_wr_flags in *u*) set -u ;; esac
    unset _wr_flags
fi
WR_MEDIADIR="${MEDIADIR:-/home/fpp/media}"
WR_LOGDIR="${LOGDIR:-$WR_MEDIADIR/logs}"

# PIDs of running daemons (anchored so a shell whose command line merely
# mentions the path doesn't match)
wr_daemon_pids() {
    pgrep -f "^(/usr/bin/)?python3 $WR_DAEMON\$" || true
}

# Stop every running daemon. Returns 1 if any survive.
wr_stop_daemon() {
    local pids
    pids=$(wr_daemon_pids)
    if [ -n "$pids" ]; then
        echo "Stopping winnerreveal (PID $(echo $pids))..."
        kill $pids 2>/dev/null || true
        for _ in $(seq 1 20); do
            [ -z "$(wr_daemon_pids)" ] && break
            sleep 0.1
        done
        pids=$(wr_daemon_pids)
        if [ -n "$pids" ]; then
            kill -9 $pids 2>/dev/null || true
            sleep 0.2
        fi
    fi
    pids=$(wr_daemon_pids)
    if [ -n "$pids" ]; then
        echo "ERROR: could not stop winnerreveal (PID $(echo $pids), owner $(ps -o user= -p $(echo $pids | cut -d' ' -f1))); run as root" >&2
        return 1
    fi
}

# Start the daemon unless one is already running.
wr_start_daemon() {
    local pids
    pids=$(wr_daemon_pids)
    if [ -n "$pids" ]; then
        echo "winnerreveal already running (PID $(echo $pids))"
        return 0
    fi
    mkdir -p "$WR_LOGDIR"
    local commit
    commit=$(git -C "$WR_PLUGIN_DIR" rev-parse --short HEAD 2>/dev/null || echo "unknown")
    echo "Starting winnerreveal daemon @ $commit..."
    # The daemon writes its own log, crashes included, through a handler that
    # follows FPP's log rotation; a redirect here would hold the file open and
    # keep writing to the rotated copy.
    MEDIADIR="$WR_MEDIADIR" LOGDIR="$WR_LOGDIR" python3 "$WR_DAEMON" >/dev/null 2>&1 </dev/null &
    echo "winnerreveal started (PID $!)"
}
