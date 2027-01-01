#!/bin/sh
# Runs StockMan as a systemd user service from this folder. Usage: ./install.sh [port]
set -eu
port=${1:-8321}
here=$(cd "$(dirname "$0")" && pwd)
units=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
mkdir -p "$units"
cat > "$units/stockman.service" <<UNIT
[Unit]
Description=StockMan metal stock list

[Service]
ExecStart=$(command -v python3) "$here/server.py" --port $port
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable stockman.service
systemctl --user restart stockman.service
systemctl --user --no-pager --lines=5 status stockman.service
