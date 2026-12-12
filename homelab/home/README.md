# Sage home

One page with a link to every service on the Kali PC and whether it is running. Lives in `~/homelab/home/`, restarts
after a reboot, listens on 127.0.0.1:5090 only.

Once, on the Kali PC, to reach it from your devices at `https://<kali-name>.ts.net/`:

```sh
sudo tailscale serve --bg http://127.0.0.1:5090
```

Add a service: add a line to `services.json`, then `docker compose restart`. `{lan}` comes from `LAN_IP` in `.env`,
`{host}` is the name you opened the page with.
