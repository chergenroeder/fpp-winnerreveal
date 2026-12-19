#!/bin/bash
# Called by FPP before fppd stops
. "$(dirname "$0")/daemon_lib.sh"
wr_stop_daemon
echo "winnerreveal stopped"
