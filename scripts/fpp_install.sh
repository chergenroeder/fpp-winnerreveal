#!/bin/bash
set -euo pipefail
# fpp-winnerreveal install script (FPP runs it as root)
PLUGIN_DIR=$(cd "$(dirname "$0")/.." && pwd)
. "$PLUGIN_DIR/scripts/daemon_lib.sh"
chmod +x "$PLUGIN_DIR/winnerreveal.py" "$PLUGIN_DIR"/scripts/*.sh "$PLUGIN_DIR/callbacks.sh" "$PLUGIN_DIR"/commands/*.sh
python3 -c "import PIL" 2>/dev/null \
    || echo "WARNING: python3-pil is missing; nothing can be drawn until it is installed" >&2
wr_stop_daemon
wr_start_daemon
echo "fpp-winnerreveal install complete"
