# Roblox sale watcher

Checks every Roblox-made accessory every 15 minutes on GitHub Actions, so it keeps running when your PC is off.
When an item that was offsale for 90+ days goes back on sale, it's added to `returns` in
[`sale_state.json`](sale_state.json) and posted to Discord (if the `DISCORD_WEBHOOK` secret is set).

The Leak Tracker's **Sale items** tab reads this file.

- Only Roblox's public catalog is used: no API key, no account data.
- Run a check right now: **Actions → Roblox sale watcher → Run workflow**.
- Discord alerts: **Settings → Secrets and variables → Actions → New repository secret**, name `DISCORD_WEBHOOK`,
  value = your Discord channel's webhook URL.
- Offsale dates marked `"est": 1` are estimates (the item was already offsale when tracking started).

## Also here: Archive Sniper

Finds underpriced archive fashion on Yahoo! Auctions, Mercari, Yahoo! Flea Market and Vinted, compared with what
the same pieces sold for. See [archive-sniper/README.md](archive-sniper/README.md).

## Also here: Tagshelf

An Android app for scanning, saving and copying NFC tags such as amiibo. See [nfc-shelf/README.md](nfc-shelf/README.md).
