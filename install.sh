#!/bin/sh
# Starts the site, then has the shared Caddy serve it at its web address. Puts Caddy's settings back if they don't work.
# Safe to run again.
set -e
cd "$(dirname "$0")"
docker compose up -d
f=/opt/proxy/Caddyfile
if grep -q '^showballot.chuckhergenroeder.com ' "$f"; then echo "The shared Caddy already has the address"; exit; fi
cp -p "$f" "$f.before-showballot"
cat >> "$f" <<'EOF'

showballot.chuckhergenroeder.com {
	encode gzip
	reverse_proxy showballot-site:80
}
EOF
if docker exec -w /etc/caddy caddy caddy validate 2>&1 | tail -1 | grep -q 'Valid configuration' && docker exec -w /etc/caddy caddy caddy reload; then
  echo "The site is set up at https://showballot.chuckhergenroeder.com"
else
  cat "$f.before-showballot" > "$f"
  echo "Caddy's settings didn't work, so they are back to what they were"
  exit 1
fi
