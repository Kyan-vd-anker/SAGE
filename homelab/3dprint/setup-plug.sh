#!/bin/sh
# Connect the Smart Life plug to the print station. Asks for your Tuya Access ID and Secret the first time;
# after that it only searches for the plug again (add --new to ask Tuya again).
set -e
cd "$(dirname "$0")"
LAN=$(ip -4 route get 1.1.1.1 | sed -n 's/.* src \([0-9]*\.[0-9]*\.[0-9]*\)\..*/\1/p')
docker compose run --rm --no-deps -e LAN="$LAN" --entrypoint /lsiopy/bin/python3 printq /app/setup_plug.py "$@"
docker compose up -d printq
