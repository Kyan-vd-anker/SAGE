# 3D printer on Kali (Ender 3 V3 SE)

Klipper, OctoPrint and the print station: one web page for the printer's stats, the queue, and adding STL or
G-code files. Models are sliced with OrcaSlicer on the Kali PC, and the full OrcaSlicer also runs in the browser. Lives in `~/homelab/3dprint/`, restarts after a
reboot, and listens on the Kali PC only. Tailscale is the way in.

| What | On Kali | From your devices (Tailscale) |
|---|---|---|
| Print station | http://127.0.0.1:5081 | https://<kali-name>.ts.net:8450 |
| OrcaSlicer | http://127.0.0.1:5082 | https://<kali-name>.ts.net:8451 |
| OctoPrint | http://127.0.0.1:5080 | https://<kali-name>.ts.net:8449 |

## Setup, by hand (once)

Run these on the Kali PC.

**1. Tailscale addresses**

```sh
sudo tailscale serve --bg --https=8449 http://127.0.0.1:5080
sudo tailscale serve --bg --https=8450 http://127.0.0.1:5081
sudo tailscale serve --bg --https=8451 http://127.0.0.1:5082
```

Before the first `docker compose up`, make OrcaSlicer's login (its web page includes a terminal):

```sh
cd ~/homelab/3dprint && (umask 077; printf 'CUSTOM_USER=%s\nPASSWORD=%s\n' "$USER" "$(openssl rand -hex 10)" > data/orca.env)
```

**2. OctoPrint.** Open port 8449, finish the first-run wizard (make your own login). Then Settings > Application Keys,
create a key called `printq`. Put it in `~/homelab/3dprint/.env`:

```ini
OCTOPRINT_API_KEY=your-key
```

Then `cd ~/homelab/3dprint && docker compose up -d printq`.

**3. USB.** Plug the printer into the Kali PC and switch it on. `docker compose restart klipper`, then check
OctoPrint says "Operational". If `data/logs/klippy.log` shows an MCU version or protocol error, the board needs new
firmware from an SD card. Ask for help before flashing.

**4. Smart plug.**
1. Pair it in the **Smart Life** app (not the LSC Smart Connect app), on your 2.4 GHz wifi. Check that you can switch
   it on and off in the app.
2. On https://iot.tuya.com make a free account, then Cloud > Create Cloud Project (data center: Central Europe).
3. In the project: Devices > Link App Account (or "Link Tuya App Account") > Add App Account. Scan the QR code with
   Smart Life: the "Me" tab, then the scan icon at the top right. The plug now shows in the project.
4. The project's Overview page shows **Access ID** and **Access Secret**.
5. Run `sh ~/homelab/3dprint/setup-plug.sh`. "API Key" is the Access ID and "API Secret" the Access Secret. Just
   press Enter for "Device ID", type `eu` for the region, and `n` for the last two questions.

It saves the key, finds the plug and restarts the print station. If it cannot find the plug, fix that and run it again: it
will not ask for the codes again (add `--new` if the key changed). Give the plug a fixed
IP address in your router. Removing it from Smart Life, or holding its button 5 seconds, changes the key: run the
script again.

**5. Sage.** In `~/.config/sage/octoprint.env` set these (the key is the one from step 2, or a second application key
called `sage`), then `systemctl --user restart sage`. See OCTOPRINT.md in the Sage repo.

```ini
SAGE_OCTOPRINT_URL=http://127.0.0.1:5080
SAGE_OCTOPRINT_API_KEY=your-key
SAGE_PRINTQUEUE_URL=http://127.0.0.1:5081
```

## Daily use

Open the print station, drop in a file, and press **Add to queue**.

**When it prints.** With **Print now** ticked it starts as soon as the printer is free. Without it, the print station
picks the start with the lowest cost over the whole print, from tomorrow's Dutch market prices (EnergyZero) and the
sun forecast on your panels (Open-Meteo). Each waiting job shows its planned time and a **Start now** button.
Prices are the market price with VAT, not your bill, but the cheap hours are the same. Tomorrow's prices appear in the
early afternoon. If no price is available, the job starts at once.

**Settings** (link on the print station): temperatures, layer height, infill, walls, supports and brim per filament,
your solar panels, how long a print may wait (24 hours), and the hours a waiting print may start (7 to 22).

- STL, 3MF or OBJ: pick quality, material, supports, infill, walls, copies, size, brim and rotation. It is sliced
  for you (PLA, PETG or TPU on the 0.4 nozzle), then queued.
- G-code: queued as it is. If you sliced it elsewhere, its start and end G-code must be `START_PRINT ...` and
  `END_PRINT`, without `M84`.

The queue turns the printer on, prints, and waits for **Bed is clear** before the next job. It turns the power off
after 15 idle minutes, once the nozzle is under 50 °C. It never turns off a printer whose temperature it cannot
read. Jobs can start on their own, so check the file and filament before you add it.

The printer's own screen does not work with Klipper here.

## OrcaSlicer in the browser

Port 8451; the login is in `~/homelab/.credentials`. It has presets for this printer, "My PLA/PETG/TPU" and four layer
heights; it opens with My PLA and 0.20 mm. To open a model, upload it with the file button in the side panel at the
left edge; it lands in the `Desktop` folder, so in OrcaSlicer choose Import and look there. To send it to the queue:

1. Click the wifi icon next to the printer name. Host `http://octoprint:5000` is filled in; paste an OctoPrint
   application key and save.
2. Slice, then choose **Upload**, not "Upload and print" (that skips the queue, the power switch and the cheap hours).
3. On the print station pick it under **Already in OctoPrint** and add it to the queue.

It uses about 0.8 to 1.3 GB of memory. `docker compose stop orcaslicer` frees it; `docker compose up -d orcaslicer`
brings it back.

The presets got the temperatures of the settings page when they were made. To copy them over again:

```sh
cd ~/homelab/3dprint && docker compose stop orcaslicer
docker compose run --rm --no-deps -v ./data/orca:/orca --entrypoint /lsiopy/bin/python3 printq /app/orca_presets.py /orca
docker compose up -d orcaslicer
```

## Automatic bed clearing

Off by default. With `AUTO_EJECT=1` in `.env`, after a finished print the queue waits for the bed to reach 30 °C and
pushes the part off the front with the print head (nozzle, fan shroud and probe). It only does this for parts at
least 20 mm tall that end before Y = 170; everything else still waits for you. There is no camera: it cannot see whether the part really came off,
and a part left behind will be hit by the next print. A catch box in front of the bed helps.

Before turning it on:
- Measure how far the print head sticks out in front of the nozzle, in mm. Put `EJECT_MAX_Y=` (220 minus that number)
  in `.env`. The default 170 assumes 50 mm.
- Turn off skirt and brim in the slicer: they are too thin to push off.
- The purge line at the left edge stays on the bed too and the next one prints on top of it. Peel it off now and
  then; back-to-back unattended prints are not fully hands-off.

Then print a 30 mm cube, stay next to the printer with your hand on the power switch, and watch the
first ejects. Very tall or well-stuck parts need a person.

## Safety

The print station has no login: anyone on your tailnet can power the printer and start prints.

Unattended printing can start a fire. Keep a smoke detector in the room and nothing flammable near the printer.

## Care

```sh
cd ~/homelab/3dprint
docker compose ps
docker compose logs printq --tail 30
docker compose pull && docker compose up -d --build
```

Updating can move Klipper to a version the printer firmware does not match; then the board needs flashing again.
