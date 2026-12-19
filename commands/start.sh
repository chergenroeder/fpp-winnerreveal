#!/bin/bash
# FPP command "Winner Reveal - Start": start the background program if it isn't
# running. fppd runs command scripts as root, which writing the overlay buffer needs.
export PATH=/usr/local/bin:/usr/bin:/bin
. "$(dirname "$0")/../scripts/daemon_lib.sh"
wr_start_daemon >/dev/null
