# ATLAS on GitHub (no phone, no server)

- **Website:** https://thanmayroobanathans.github.io/ATLAS-/ (GitHub Pages, built from `site/`).
- **Search a topic:** Actions tab -> "Discover" -> Run workflow -> type a topic. Runs on GitHub's machines, which have real internet access.
- **Also runs:** daily at 07:47 India time, and whenever ATLAS code is pushed.
- **Persistence:** results live in `public-data/atlas.db` (SQLite, committed by the workflow) and are exported to `site/data/*.json`. Re-runs merge duplicates.
- **Honesty:** every retrieval attempt (ok or failed, with reason) is in the Retrieval log tab; opportunities show their official source URL, retrieval time and the quoted text each requirement was read from.
- **Public:** the repo and site are public, so only public postings and fetch logs are stored. Your profile, CV, Gmail and outreach drafts are NOT part of this site (they need the private app).

One-time setup: repository Settings -> Pages -> Build and deployment -> Source: **GitHub Actions**. Until then the discovery job still runs and saves data; only the website publish step fails.
