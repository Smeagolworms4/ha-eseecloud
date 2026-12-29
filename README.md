<p align="center">
  <img src="assets/icon.png" width="128" alt="EseeCloud local logo"/>
</p>

<h1 align="center">EseeCloud / JUAN — Home Assistant (local)</h1>

<p align="center">
  <b>Live video, wake-up, spotlight, PTZ and battery for EseeCloud / JUAN Wi-Fi battery cameras — driven locally from Home Assistant, without the EseeCloud web/app.</b>
</p>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS Custom"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2024.11%2B-41BDF5.svg" alt="HA 2024.11+">
  <img src="https://img.shields.io/badge/license-MIT-green.svg" alt="MIT">
</p>

---

## What is this?

These cameras (EseeCloud / JUAN / "dvr163" ecosystem, e.g. models `B4-Q-AP`, Anyka `AK3918` SoC) normally only work through the vendor cloud and app. This project talks their **kp2p** protocol directly so you can use the camera **from your own Home Assistant**:

* 📹 **Live video** (H.264 or H.265, auto-detected) served through a tiny **go2rtc** bridge — proven, low latency, no transcoding.
* 🟢 **Online / offline** state (battery cameras sleep most of the time).
* 🔋 **Battery / signal / last-seen** sensors.
* 💡 **Spotlight / floodlight** on-off.
* 🔘 **Wake-up** button and **PTZ** (up / down / left / right).

> **Interoperability project for hardware you own, for local use.** It does not break, bypass or disable any protection or DRM; it re-implements the client side of a protocol to talk to *your* camera on *your* network. Not affiliated with, nor endorsed by, EseeCloud / JUAN / dvr163. Use at your own risk.

---

## How it works

```
   ┌──────────────┐    kp2p (cloud rendez-vous + relay)   ┌───────────────┐
   │   Camera      │◀────────────────────────────────────▶│  go2rtc_bridge │  stream.py
   │ (battery/solar)│        H.264/H.265 Annex-B           │  (in go2rtc)   │──┐
   └──────────────┘                                        └───────────────┘  │ RTSP
                                                                               ▼
                                         ┌──────────────────────────────────────────┐
                                         │ Home Assistant — custom_component eseecloud │
                                         │  camera · light · buttons · sensors         │
                                         └──────────────────────────────────────────┘
```

* The **go2rtc bridge** (`go2rtc_bridge/`) runs `stream.py` as a go2rtc `exec:` source and exposes the camera as an RTSP stream.
* The **Home Assistant integration** (`custom_components/eseecloud/`) adds the camera entity (pointing at that RTSP stream) plus the control entities (wake, light, PTZ) and the cloud-based online sensor.

---

## Part 1 — the go2rtc bridge

You need a machine that is always on and on the same network as Home Assistant (the HA host itself is perfect). The easiest way is the official `alexxit/go2rtc` Docker image, which already bundles `python3` + `ffmpeg` (this project has **zero Python dependencies** — standard library only).

1. Put the bridge files somewhere persistent, e.g. `/share/esee/`:

   ```
   /share/esee/
     ├── proto.py  ngw.py  wakeup.py  stream.py
     └── go2rtc.yaml
   ```

2. Create `go2rtc.yaml` (replace `<ESEEID>` and `<HASH>` with your camera's values — see below):

   ```yaml
   api:   { listen: ":11985" }
   rtsp:  { listen: ":18654" }
   streams:
     camera:
       - 'exec:sh -c "cd /config && python3 stream.py <ESEEID> --hash <HASH> --stream 1
          | ffmpeg -analyzeduration 2M -probesize 2M -i pipe:0 -c:v copy -rtsp_transport tcp -f rtsp {output}"'
   ```
   > `--stream 1` = sub-stream (800×448), `--stream 0` = main/HD. Add `--wake` to try waking a sleeping camera on connect.

3. Run the container (host networking so RTSP is reachable from HA):

   ```bash
   docker run -d --name esee-go2rtc --network host --restart unless-stopped \
     -v /share/esee:/config alexxit/go2rtc:latest
   ```

4. Check it: `rtsp://<host-ip>:18654/camera` should play in VLC/ffprobe when the camera is online.

A sample `go2rtc_bridge/go2rtc.yaml.example` is included.

---

## Part 2 — the Home Assistant integration

### Install via HACS (recommended)

1. HACS → ⋮ → **Custom repositories** → add this repo, category **Integration**.
2. Install **EseeCloud / JUAN (local)** and restart Home Assistant.

### Manual install

Copy `custom_components/eseecloud/` into your HA `config/custom_components/` and restart.

### Configure

**Settings → Devices & Services → + Add Integration → “EseeCloud / JUAN (local)”** and fill in:

| Field | Description |
|-------|-------------|
| **EseeID** | Your camera's P2P id (digits). |
| **Login hash** | The admin login hash of the camera (see below). |
| **RTSP URL** | The go2rtc stream, e.g. `rtsp://192.168.1.10:18654/camera`. |
| **Cloud user / password** *(optional)* | Your EseeCloud account, only used for the **Online** sensor. |

This creates one device with: `camera`, `binary_sensor` (online), `sensor` (battery / signal / last seen), `light` (spotlight) and `button` (wake + 4× PTZ).

---

## Finding your EseeID and login hash

* **EseeID** — shown in the EseeCloud app under the device info / share screen, or in the serial (`JABxxx<ESEEID>`).
* **Login hash** — the 32-hex admin password hash sent by the app at login (kp2p opcode `0x8c`, offset 1024). The vendor app derives it from the device password; the derivation isn't reproduced here, so the simplest way is to read it once from a local packet capture of the app (PCAPdroid), as this is plaintext on the wire.

---

## Status

| Feature | State |
|---------|-------|
| Live video (H.264/H.265) | ✅ proven end-to-end |
| Online sensor (cloud) | ✅ working |
| Wake-up | 🧪 reverse-engineered from firmware, needs field validation |
| Spotlight / PTZ / battery via kp2p | 🧪 implemented, pending live validation |

Contributions and captures from other models are very welcome.

---

## Going fully local (roadmap)

By default the camera is reached through the vendor's cloud **rendez-vous** (NGW) and a
relay, and a sleeping battery camera is woken through `pm.dvr163.com`. Two experimental
tools (in [`go2rtc_bridge/`](go2rtc_bridge/)) aim to remove the cloud entirely. Both need
the camera **charged and online** to capture/validate, and they do **not** break any
protection — the camera firmware simply doesn't verify TLS certificates.

### 1. Direct LAN video — `lan_discover.py`

An awake camera runs a "SOUP" discovery server on **UDP 9015**. If Home Assistant is on
the **same subnet**, we can find the camera and connect directly, bypassing the cloud relay.

```bash
python3 lan_discover.py --eseeid <ESEEID> --broadcast 192.168.x.255 --time 10
```

It dumps every response so the exact format/ports can be locked in, then wired into
`stream.py` (try-LAN-first, fall back to the cloud relay).

### 2. Local wake-up — `fake_pm.py`

The native client **accepts a self-signed certificate**, so we can stand up a local server
impersonating `pm.dvr163.com` and wake the camera without the cloud.

1. Point the **camera's DNS** for `pm.dvr163.com` at the box (router / Pi-hole / AdGuard / dnsmasq).
2. Run the logging server (phase 1 = capture the device-side protocol in clear text):
   ```bash
   sudo python3 fake_pm.py --log /tmp/pm_capture.log
   ```
3. Once the registration / push protocol is known, phase 2 replies to keep the session and
   sends the wake on demand — a fully local wake-up.

> Keep a split-DNS if you still want the official app's wake to work in parallel.

## Contributing

Contributions are very welcome — especially **captures and reports for other camera models**. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for how to help, the dev guidelines (no dependencies, no secrets, local-use only), and how to test a change. There are issue templates for bug reports and new-model support, and a PR template.

Please **scrub personal data** (EseeID, login hash, account e-mail, IP, MAC) from anything you share.

## Support / Donate 💛

If this project saved you from the vendor cloud, you can support the work:

<p>
  <a href="https://www.buymeacoffee.com/smeagolworms4"><img src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-FFDD00?logo=buymeacoffee&logoColor=black" alt="Buy Me a Coffee"></a>
  <a href="https://www.paypal.com/donate/?business=SURRPGEXF4YVU&no_recurring=0"><img src="https://img.shields.io/badge/PayPal-donate-00457C?logo=paypal&logoColor=white" alt="PayPal"></a>
  <a href="https://github.com/sponsors/Smeagolworms4"><img src="https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white" alt="GitHub Sponsors"></a>
</p>

- ☕ Buy Me a Coffee: https://www.buymeacoffee.com/smeagolworms4
- 💙 PayPal: https://www.paypal.com/donate/?business=SURRPGEXF4YVU&no_recurring=0
- 💖 GitHub Sponsors: https://github.com/sponsors/Smeagolworms4

## Credits & license

Built by reverse-engineering the kp2p protocol of hardware owned by the author, for local interoperability. Released under the **MIT License** (see [`LICENSE`](LICENSE)).
