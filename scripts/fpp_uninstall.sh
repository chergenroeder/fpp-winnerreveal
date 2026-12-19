#!/bin/bash
# fpp-winnerreveal uninstall script (safe to run more than once)
. "$(dirname "$0")/daemon_lib.sh"
wr_stop_daemon || true
# A real uninstall removes its settings, the lineup (family names) and the
# feed token. FPP 10.4+ passes FPP_PLUGIN_REINSTALL=1 on a Reinstall: keep them then.
if [ "${FPP_PLUGIN_REINSTALL:-}" != "1" ]; then
    rm -f "$WR_MEDIADIR/config/plugin.fpp-winnerreveal.json"
    rm -rf "$WR_MEDIADIR/plugindata/fpp-winnerreveal"
fi
echo "fpp-winnerreveal uninstall complete"
