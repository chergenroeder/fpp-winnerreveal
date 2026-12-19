#!/bin/bash
# Shared by the FPP command scripts (sourced, not run). fppd waits for a
# command script to finish, so keep every request short.
export PATH=/usr/local/bin:/usr/bin:/bin

WR_API="${WR_API:-http://127.0.0.1:32341/api/plugin/winnerreveal}"

# wr_post <endpoint> <json body>; prints the daemon's reply, fails on an error
wr_post() {
    local out
    out=$(curl -s --connect-timeout 1 --max-time "${WR_MAX_TIME:-3}" -X POST "$WR_API/$1" \
          -H 'Content-Type: application/json' -d "$2" -w '\n%{http_code}') \
        || { echo "winnerreveal: $1 request failed (daemon not running?)" >&2; return 1; }
    local code="${out##*$'\n'}" body="${out%$'\n'*}"
    if [ "$code" != "200" ]; then
        echo "winnerreveal: $1: $body" >&2
        return 1
    fi
    echo "$body"
}
