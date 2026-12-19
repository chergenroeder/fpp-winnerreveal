#!/bin/bash
# FPP command "Winner Reveal - Test Mode": <On|Off|Toggle>
. "$(dirname "$0")/common.sh"
case "$(echo "${1:-On}" | tr '[:upper:]' '[:lower:]')" in
    on|true|1)   V=true ;;
    off|false|0) V=false ;;
    toggle)      V='"toggle"' ;;
    *) echo "winnerreveal: state must be On, Off or Toggle (got '$1')" >&2; exit 1 ;;
esac
wr_post testmode "{\"test_mode\": $V}" >/dev/null
