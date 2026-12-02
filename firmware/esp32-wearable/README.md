# Sage ESP32 wearable

This firmware targets the ESP32-WROOM-32 belt wearable with an SH1106 OLED, a push-to-talk button, Wi-Fi, and AirPods as the Bluetooth headset. It uses Bluetooth Classic for the AirPods and Wi-Fi for the phone control page and Sage voice service.

## Features

- A responsive phone control page hosted by the wearable.
- Wi-Fi and Sage voice gateway configuration saved in NVS.
- A passphrase-protected settings and Bluetooth API. The access passphrase is the setup access-point password.
- AirPods discovery, explicit connect/disconnect, and optional auto-connect.
- Live Wi-Fi, Sage, microphone, HFP, and A2DP status.
- Push-to-talk from the physical button or the phone page; select hold-to-talk or tap-to-toggle for the button.
- AirPods microphone capture over HFP CVSD (8 kHz mono), signed upload to Sage, and Sage reply playback through the AirPods HFP link.
- Adjustable capture limit (3–8 seconds), OLED contrast, device name, and headset preference.
- The Sage voice secret is stored in NVS and is never sent back to the phone page.

The voice endpoint accepts the wearable's signed 8 kHz PCM and resamples it to the 16 kHz format Sage uses internally. The AirPods must support the standard Bluetooth headset (HFP) profile. This firmware is for spoken exchanges; it does not stream music over A2DP.

## Build and flash

Use ESP-IDF 5.5.x in PowerShell or Command Prompt:

```powershell
cd "C:\Github Sage\SAGE\firmware\esp32-wearable"
idf.py set-target esp32
idf.py menuconfig
idf.py build
idf.py -p COMx flash monitor
```

In **Sage wearable** menuconfig, set a private setup access-point password before flashing. The same password protects phone controls. Also verify the push-to-talk GPIO (default GPIO0), OLED pins (SDA 21, SCL 22), address (0x3c), and the AP password. Do not expose the wearable's plain-HTTP control page to the public internet.

## First setup from your phone

1. Flash and power the wearable.
2. Join Wi-Fi **Sage-Wearable-Setup** using the setup password you configured.
3. Open **http://192.168.4.1** on the phone.
4. Enter the setup password as the wearable access passphrase, then open **Settings**.
5. Add the 2.4 GHz Wi-Fi name/password, Sage computer's LAN IP or local DNS name, and the same voice secret configured as Sage's `SAGE_VOICE_SECRET`. Save.
6. After the wearable restarts, join the same Wi-Fi network as the wearable and open the device address displayed in **Live status**. The access passphrase is still the setup access-point password.
7. Open **Connections**, place AirPods in pairing mode, press **Scan nearby**, and select **Connect**. Wait until Live status says the headset voice connection is connected.
8. Open **Talk** or use the physical button. Speak while listening is active, then stop; Sage's spoken response is played through the AirPods.

Keep the phone page and wearable on a trusted local network. The page uses HTTP because the ESP32 hosts it directly; the control APIs require the setup passphrase, but HTTP does not encrypt data in transit. Do not port-forward it or use an untrusted Wi-Fi network.

## Troubleshooting

- **AirPods do not appear:** put the AirPods case close to the wearable, open it, hold the case button until the light flashes white, and scan again. Some AirPods generations or previously paired devices may refuse a generic Bluetooth host connection.
- **Headset shows connected but Sage gets no speech:** check that the HFP voice status is connected, Sage's voice gateway is running on port 8002, the device IP is allowed by `SAGE_ALLOWED_CLIENT_IPS`, the voice secret matches, and the wearable has network time. The wearable needs internet or a working local NTP server to sign requests with a current timestamp.
- **Sage replies are silent:** keep the AirPods HFP connection active and check the serial log for HTTP errors. Restart the wearable and reconnect the headset.
- **Wi-Fi drops during setup:** use a 2.4 GHz WPA2-Personal network. The ESP32-WROOM cannot join a 5 GHz-only network.
- **Button enters download mode:** GPIO0 is also the ESP32-WROOM BOOT pin. Release it before resetting or powering the board.
