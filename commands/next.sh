#!/bin/bash
# FPP command "Winner Reveal - Next": the next screen (after the last one, ends the reveal)
. "$(dirname "$0")/common.sh"
wr_post next '{}' >/dev/null
