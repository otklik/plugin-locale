# Plugin Locale

- OUTPUT LANGUAGE: Russian (all user-facing docs and replies).
- Keep runtime translation offline by default; network calls happen only on explicit user action in `providers.py`.
- Never import, require, or execute target plugin code inside the manager or scanner (`scan.cjs` parses sources strictly as data).
- Never modify upstream installed plugin files in place; patch only staged copies (Orca) or managed overlay files + scoped `cordis.patch.yml` block (DSH).
- Never persist API keys, user terms, local builds, or `.local/` data into Git.
- Run `python test_local.py` after every code change.
