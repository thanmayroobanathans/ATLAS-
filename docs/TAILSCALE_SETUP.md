# Reaching ATLAS from your other devices with Tailscale (optional)

**Status: not tested.** There is no tailnet in the sandbox. The bind rules below are tested (the start script accepts 127.0.0.1 and 100.64.0.0/10 addresses and refuses everything else); the rest follows Tailscale's documented behaviour and has to be confirmed on your devices.

## Default: this phone only

Out of the box ATLAS binds `127.0.0.1:8000`. Open `http://127.0.0.1:8000` in Chrome **on the same phone**. Nothing else can connect. This needs no Tailscale.

## Optional: your other devices on your private tailnet

1. Install the **official Tailscale app** on the phone and on the device you want to browse from; sign in to the same tailnet; turn the VPN on.
2. Find the phone's Tailscale address in the app (it looks like `100.x.y.z`).
3. Edit `~/atlas-data/atlas.env` (private file) and set `ATLAS_BIND_ADDR=100.x.y.z`. Keep `ATLAS_ALLOW_REGISTRATION=false`.
4. `deploy/termux/termux_stop.sh && deploy/termux/termux_start.sh`
5. From another tailnet device open **`http://100.x.y.z:8000`** (your exact address). Traffic between tailnet devices is encrypted by Tailscale even though the URL says http.

## What the scripts enforce

- They refuse `0.0.0.0`, `::`, LAN and public addresses. There is no setting that exposes ATLAS to your Wi-Fi.
- A non-loopback bind refuses to start while registration is enabled. Login is always required; the database and its files have no network port at all (SQLite).
- No port forwarding, no public URL, no credentials in URLs (tokens travel in headers).
- `tailscale serve` was not evaluated and is not needed. It would add HTTPS but also another moving part; skipped on purpose.

## If it does not work

- `termux_status.sh` shows the address ATLAS believes it is on.
- "bind failed" at start usually means the Tailscale VPN is off, so the address does not exist; turn it on or set `ATLAS_BIND_ADDR=127.0.0.1`.
- Tailscale ACLs may block the connection; check the admin console.
- Revert any time: set `ATLAS_BIND_ADDR=127.0.0.1` and restart.
