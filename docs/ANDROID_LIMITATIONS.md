# Android limitations (read before relying on the phone)

ATLAS on Termux is a convenience for one person. It is **not a 24/7 server** and nothing here promises that.

- **Android may kill Termux.** Since Android 12 the "phantom process killer" can end background processes, and vendors add their own battery managers. `termux-wake-lock` (used by the start script) helps; it does not guarantee. Exempt Termux from battery optimisation (Settings, Apps, Termux, Battery, Unrestricted) and keep the Termux notification visible. If your phone still kills it, run the start script when you need ATLAS.
- **After a reboot ATLAS is not running** unless you installed *Termux:Boot* (separate app, open it once) and used `termux_install.sh --boot`. Boot start waits 30 s for the network and Tailscale; it can still fail if the phone is locked and storage is not yet decrypted. Check with `termux_status.sh`.
- **Sudden kill is survivable.** SQLite runs in WAL mode; a `kill -9` was tested (restart, same data, login works). A stop through `termux_stop.sh` also folds the log into the main file. Take backups anyway.
- **Scheduled work only runs while ATLAS runs.** Discovery, follow-up suggestions and any background tasks pause when the process is killed.
- **Network changes** (Wi-Fi to mobile) do not stop a loopback-bound server. A Tailscale-bound server needs the Tailscale VPN up; if it is off, the Tailscale address does not exist and the start script's bind fails with a clear message instead of falling back to a wider address.
- **Storage:** data lives in Termux's private home (`~/atlas-data`), protected by Android's app sandbox, not by extra encryption. Uninstalling Termux or clearing its data deletes ATLAS **and** its backups. Copy backups off the phone (see TERMUX_DEPLOYMENT).
- **Native packages:** `cryptography` comes from Termux's package. `bcrypt` and `pydantic-core` may have to compile from source (needs `rust`, takes minutes, uses battery); a Termux package for `pydantic-core` could not be confirmed from here. Not verified on a phone.
- **No PostgreSQL on the phone by design** (see TERMUX_DEPLOYMENT, "Database decision").
- **Gmail** needs a browser sign-in with Google on the phone and the redirect step in OUTREACH_INTELLIGENCE.md.
- **Limits of testing:** everything in the phone bundle was exercised on Linux with the same shell scripts, in a simulated Termux directory (no `pkg`, no `termux-wake-lock`, no Android). The first real run on your phone is the first real test of the Android-specific parts.
