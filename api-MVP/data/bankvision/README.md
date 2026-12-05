# BankVision candidate set

`sources.csv` preserves all 30 user-supplied candidate IDs and URLs. Their rights are unknown, so every row remains pending and the downloader skips all of them. The legacy `manifest.json` is retained as an empty compatibility placeholder; `scripts/download_bankvision.py` reads `sources.csv`. To authorize a row, document permission and attribution, then set `reuse_status` to `authorized:<evidence reference>` and `license` to verified terms. The explicit `--allow-authorized-download` flag is still required. Unknown rights remain pending. 403s and paywalls are terminal; do not work around them.

Raw data is local-only. See `.gitignore` and `api-MVP/.dockerignore`. The downloader is opt-in and does not download anything by default.
