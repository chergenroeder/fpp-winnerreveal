#!/bin/bash
# FPP command "Winner Reveal - Fetch Results": load the lineup from the results feed
. "$(dirname "$0")/common.sh"
WR_MAX_TIME=12 wr_post fetch '{}' >/dev/null
