# Show Ballot website

The source of https://showballot.chuckhergenroeder.com. Show Ballot doesn't have its own public repository yet, so its website is kept on this branch, next to its companion plugin. The Winner Reveal plugin itself is on the `main` branch, which this branch shares no history with.

- `public/`: the site. Plain HTML, CSS and JavaScript, no build step. Every name, address and entry in the screenshots is made up.
- `Caddyfile`, `docker-compose.yml`: the container on the server.
- `install.sh`: starts it and adds its address to the server's shared Caddy, in `/opt/proxy`.

The first time, on the server as root:

    git clone --depth 1 -b showballot-website https://github.com/chergenroeder/fpp-winnerreveal /opt/showballot-site
    sh /opt/showballot-site/install.sh

To put a change to the pages live after pushing it:

    git -C /opt/showballot-site pull

Visits and button presses are counted by Umami, at https://stats.chuckhergenroeder.com. A link or button with `data-umami-event` is counted under that name.

After a change to `Caddyfile` or `docker-compose.yml`, also run `docker compose up -d --force-recreate` there.
