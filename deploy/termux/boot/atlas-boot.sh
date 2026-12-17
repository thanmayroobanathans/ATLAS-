#!/data/data/com.termux/files/usr/bin/sh
# Installed to ~/.termux/boot/ by termux_install.sh --boot. Runs after the phone boots (needs the Termux:Boot app).
termux-wake-lock
sleep 30      # let Wi-Fi and the Tailscale VPN come up first
mkdir -p "$HOME/atlas-data/logs"
"__ATLAS_HOME__/deploy/termux/termux_start.sh" >> "$HOME/atlas-data/logs/boot.log" 2>&1
