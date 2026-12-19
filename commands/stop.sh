#!/bin/bash
# FPP command "Winner Reveal - Stop": blank the matrix, turn the model off, bring Show Marquee back
. "$(dirname "$0")/common.sh"
wr_post stop '{}' >/dev/null
