#!/bin/bash
# FPP command "Winner Reveal - Play": <Auto|Step>
. "$(dirname "$0")/common.sh"
case "$(echo "${1:-Auto}" | tr '[:upper:]' '[:lower:]')" in
    step) MODE=step ;;
    *)    MODE=auto ;;
esac
wr_post play "{\"mode\": \"$MODE\"}" >/dev/null
