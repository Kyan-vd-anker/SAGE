# 3D printer on Kali: design (approved and built; see homelab/3dprint/README.md)

## Intent
Print on an Ender 3 V3 SE from anywhere on the owner's tailnet, with a queue, automatic power,
and automatic bed clearing where it is safe. Sage can drive it. Never exposed publicly.

## Known
- Ender 3 V3 SE, PEI plate, USB to the Kali PC (not plugged in yet). Owner says Klipper firmware is on the board.
- LSC 3202087 plug (Tuya, protocol 3.5), not paired yet.
- Kali: ~2 GB RAM free, heavy swap. Tailscale serve 8443-8448 taken.

## Change on 2026-12-12 (owner's request)
OrcaSlicer replaces Kiri:Moto. Only its command-line slicer is used, inside the queue container (no desktop GUI,
no extra port). The queue page became the print station: STL/3MF/OBJ/G-code upload with slicing options, printer
stats, pause/cancel. Items 3 and 4 below are superseded accordingly.

## Parts (`~/homelab/3dprint/`, Docker, restart unless-stopped)
1. Klipper + OctoPrint from mkuf/prind (the profile without Moonraker), printer device passed through by
   `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`. prind mounts all of `/dev` (privileged), so a re-plug
   after a power cut is picked up. Do not publish its web proxy on port 80; bind to 127.0.0.1.
   Cap the Klipper container's memory so it is not swapped out, if the host supports it. Config base: 0xD34D/ender3-v3-se-klipper-config.
2. The queue service (see below) is the only thing that talks to the plug, using `tinytuya`, so no power plugin is
   needed (the plug takes one local session). Its page also has manual on/off.
   - Before a queued print: power on, wait, FIRMWARE_RESTART, connect, then start.
   - Off after idle, only when the hotend is below 50 C. Never while printing or paused, including prints started
     in OctoPrint directly.
3. Slicer: Kiri:Moto, self-hosted. It slices in the viewing browser, so it costs Kali almost no RAM.
   Sending straight to the queue is unconfirmed; fallback is download the file and upload it on the queue page.
4. Tailscale only: services bind 127.0.0.1; owner runs `sudo tailscale serve` (OctoPrint 8449, queue 8450, slicer 8451).
5. Sage addon `octoprint`: add to queue (same direct-command guard as printing), list queue, "bed is clear", power status. Tests for the new logic.
6. README in the folder: URLs, setup, manual steps.

## Queue: approaches
Something has to run "power on, wait, FIRMWARE_RESTART, connect, start". A queue that lives inside OctoPrint
cannot: it only runs while the printer is already connected.
- **A (recommended): small queue service on Kali** (one container, a simple web page and API). It owns the queue
  and the whole sequence: power, cooldown, clearing, next job. Runs without Sage; Sage calls its API.
- B: Continuous Print plugin plus a helper that powers the printer. Ready made queue page, but no release since
  April 2024, Klipper support unknown, and the helper is still extra code.
- C: queue inside the Sage addon. Printing would stop whenever Sage is not running.

## Bed clearing
No extra hardware: wait until the bed is cold (`TEMPERATURE_WAIT SENSOR=heater_bed MAXIMUM=30`), then the
gantry pushes the part off the front. Works only for parts tall and solid enough to push. Flat or thin parts
stop the queue until a person says "bed is clear". Stays off until tested by hand with the owner watching.
Extra hardware (later, if wanted): flexing/ejector mechanism or a belt printer.

## Not working / risks
- The printer's own screen does not work with this Klipper config.
- Strain gauge auto Z-offset needs a fork; plan is to set Z-offset by hand once.
- If the board firmware does not match the Klipper version: reflash by SD card, only after asking.
- Low RAM can stall Klipper and ruin a print. Test with a real print; a Raspberry Pi is the fallback.
- USB may keep the board powered while the plug is off. To be tested.
- Unattended printing and powering on: keep a smoke detector nearby.

## Owner does by hand
1. Pair the plug in the **Smart Life** app, not the LSC app: the key tool only works with Smart Life or Tuya Smart.
2. Give the plug a fixed IP address in the router.
3. Make a free iot.tuya.com project, link Smart Life by QR code, give its Access ID and Secret to the key wizard.
4. Plug the USB cable into the Kali PC.
5. Run the `sudo` commands.
6. Watch the first bed-clearing test.

## Order of work
USB + Klipper talking → OctoPrint + Tailscale → plug → slicer → queue → bed clearing → Sage → docs.

## Added: cheap-power timing, filament settings, OrcaSlicer in the browser

- A job is either "print now" or planned: cheapest whole-print window over day-ahead prices minus the solar share,
  within a maximum wait and allowed start hours (`printq/energy.py`). "Print now" jobs pass waiting ones.
- `/settings` page, stored in `data/settings.json` (`printq/settings.py`).
- `orcaslicer` service on 127.0.0.1:5082 with login; presets made by `printq/orca_presets.py`.
