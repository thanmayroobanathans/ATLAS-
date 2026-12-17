# ATLAS on an Android phone with Termux

Goal: private, self-hosted, free ATLAS on your phone, used in Chrome on the same phone (optionally from your own devices over Tailscale). No systemd, Docker, root or sudo is assumed anywhere.

## Who ran what

| Step | Tested by Claude (Linux, simulated phone directory) | You must run on the phone |
|---|---|---|
| Bundle build, secret/data leak check | yes | download and verify checksum |
| `termux_install.sh --no-pkg`: venv, dependencies, config, migrations, first account | yes | the full script, including `pkg install` |
| `termux_start.sh`: start, duplicate detection, health wait, pre-start backup | yes | yes |
| `termux_stop.sh`, `termux_status.sh` | yes | yes |
| Refusal of `0.0.0.0`/LAN/public binds; non-loopback bind refuses to start with registration on | yes | n/a |
| Login required, registration refused, `kill -9` then restart with data intact | yes | yes |
| Backup, restore (pytest + shell), PostgreSQL to SQLite import with row-count check on real data | yes | restore on the phone |
| `termux_update.sh`: good update, tampered bundle refused, **failed migration rolled back (code and data)** | yes | yes |
| `pkg`, `termux-wake-lock`, Termux:Boot, battery behaviour, native-package builds (bcrypt, pydantic-core) | **no** | yes |
| Tailscale access | **no** | yes (see TAILSCALE_SETUP.md) |
| Real Gmail | **no** | yes (see OUTREACH_INTELLIGENCE.md) |

Nothing has been deployed to your phone. Claude's environment cannot reach it.

## Database decision: SQLite on the phone

Audit of the code base: PostgreSQL-specific items are the migrations' server defaults (`'[]'::jsonb`, revisions 0001 to 0006), one partial unique index, `FOR UPDATE SKIP LOCKED` in the task queue, and `psycopg[binary]` (no Android wheel). The models themselves are portable (JSON falls back from JSONB; `ilike` is translated).

Decision: **SQLite (WAL mode) is the phone's database**; PostgreSQL stays the default for development. Reasons: no server process to be killed by Android, no initdb or shared-memory tuning in Termux, one file to back up with SQLite's online-backup API, and the `psycopg` native dependency disappears. PostgreSQL does exist as a Termux package (the fetched build script showed version 18.7), but running a database server under Android's process killer was judged the larger risk. Not tested on Android either way.

What changed to support it, all tested:
- `db.py`: SQLite engine with WAL, `synchronous=NORMAL`, foreign keys ON, 15 s busy timeout.
- `models.py`: partial index also declared for SQLite; a timezone-safe datetime type (SQLite returns naive datetimes; this was a real bug the SQLite test run found).
- `migrate.py`: a fresh SQLite file is built from the models and stamped at head (a test proves the columns equal the models'); existing SQLite files upgrade normally. Revisions after 0007 must be batch-safe (`render_as_batch` is on for SQLite).
- `tasks.py`: the per-task heartbeat is skipped on SQLite (a second writer deadlocked a single-writer database; found by the SQLite test run).
- **One process only** on SQLite. The scripts never start a second one.
- Whole suite on SQLite: run with `ATLAS_TEST_DATABASE_URL=sqlite:////tmp/atlas_test.db python -m pytest` (the PostgreSQL migration-chain tests are skipped there by design).

## Security before you run it

- Registration is disabled by default in the phone config; the first account is created from the terminal (`scripts/create_user.py`).
- **Do not reuse the development password.** Importing your existing data forces `set_password.py` for the first account. Use a new password of 12+ characters.
- Secrets never live in Git or the bundle: `~/atlas-data/.secret_key` and `atlas.env` are created on the phone with mode 600, `~/atlas-data` is mode 700. The bundle builder excludes databases, keys, `.env`, `data/` and `captures/`, and the test listing was checked.
- The database has no network port. The app binds loopback by default, or a Tailscale address only.
- OAuth tokens and your email password are stored encrypted with the secret key. **Back up the key with the database** (`termux_backup.sh --with-key`) or you will have to reconnect Gmail after a restore.
- Cross-user isolation is covered by tests for every outreach endpoint.

## Install (on the phone)

1. Install Termux from F-Droid or its GitHub releases (the Play Store build is unmaintained).
2. Copy `atlas-termux-bundle.tar.gz` and its `.sha256` into Termux's home (use `termux-setup-storage`, then `cp ~/storage/downloads/atlas-termux-bundle.* ~`). Verify:
   ```
   cd ~ && sha256sum -c atlas-termux-bundle.tar.gz.sha256
   tar -xzf atlas-termux-bundle.tar.gz     # creates ~/atlas
   cd ~/atlas
   ```
3. Install and set up (asks for your email and a password):
   ```
   deploy/termux/termux_install.sh           # add --boot to start after reboot (needs Termux:Boot)
   ```
   To bring your existing data from this sandbox instead, first create the export where ATLAS runs (`python scripts/db_tool.py export atlas-export.json`), copy that file to the phone (it holds password hashes: treat it as a secret and delete it afterwards), then `deploy/termux/termux_install.sh --import ~/atlas-export.json`.
4. Start and use:
   ```
   deploy/termux/termux_start.sh        # prints the URL: http://127.0.0.1:8000
   ```
   Open that address in Chrome on the same phone. Status: `termux_status.sh`. Stop: `termux_stop.sh` (`--force` after 20 s if needed).

## Everyday commands

```
deploy/termux/termux_status.sh
deploy/termux/termux_backup.sh [--with-key]       # also happens automatically at every start (newest 14 kept)
deploy/termux/termux_update.sh NEWBUNDLE.tar.gz NEWBUNDLE.tar.gz.sha256
python scripts/db_tool.py restore ~/atlas-data/backups/atlas-<time>.db --yes   # run termux_stop.sh first; the replaced file is kept as .before-restore-*
python scripts/db_tool.py check
```
Use `.venv/bin/python` for the python commands, from `~/atlas`, with `DATABASE_URL=sqlite:////data/data/com.termux/files/home/atlas-data/atlas.db` (the `termux_*` scripts set it for you).

## Update behaviour

`termux_update.sh` verifies the checksum, **aborts if the backup fails**, stops ATLAS, keeps the old code in `~/atlas.prev`, installs, migrates, restarts. If dependencies or migration fail it restores the old code and the pre-update database and restarts. Tested with a deliberately broken migration.

## If pip cannot build a package

The installer installs `python-cryptography` from Termux and creates the venv with `--system-site-packages`. `bcrypt` and `pydantic-core` may compile from source: that needs `pkg install rust binutils` (the installer does this) and several minutes. If it still fails, note the failing package and error and report it; do not substitute packages that change authentication. Not verified on a phone.

## Copies off the phone

Termux's data is deleted if you uninstall Termux or clear its storage. Periodically copy the newest `~/atlas-data/backups/atlas-*.db` (plus the key backup) to a place you trust, for example `cp` into `~/storage/downloads` and move it to another device. ATLAS never uploads backups anywhere.


## Proving live discovery on the phone

Discovery needs the phone's own internet connection; the build sandbox had none (DNS did not resolve), so live retrieval has **not** been demonstrated by the builder. Run this on the phone and read the output yourself:

    cd ~/atlas/atlas
    python scripts/discovery_trial.py            # starter set of official public job boards
    python scripts/discovery_trial.py --report-only

It prints, per source, what was found or why it failed (network / robots / http / blocked), every fetch attempt with its time, whether it was a live fetch, each stored opportunity with its source URL, and requirement evidence quotes. In the app: Settings -> "Run discovery" (adds the starter sources if you have none). A board with no internship-titled posting legitimately yields 0; a wrong board token records an HTTP 404. Nothing is invented.

The database is `~/atlas-data/atlas.db` (see `termux_status.sh`). Restart ATLAS and the records remain.

### Topic search

In Settings, type a topic (for example "perovskite solar cell internship") and tap Run discovery. ATLAS searches OpenAlex for institutions working on that topic, reads their official websites (robots.txt respected), keeps only careers/internship links on the same official domain, adds them as sources, then runs discovery over every source. The result shows what the topic step found, added, or failed on. Needs the phone's internet; not yet exercised live by the builder.

Running scripts by hand needs the database path: `export DATABASE_URL=sqlite:///$HOME/atlas-data/atlas.db` and use `.venv/bin/python`.
