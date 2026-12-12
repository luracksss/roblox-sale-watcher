# Tagshelf

An Android app that keeps your NFC tags on a shelf: scan amiibo, stickers, cards and key fobs,
then copy them onto other tags or have your phone answer as one.

## Get the app

On your Android phone, download **[Tagshelf.apk](https://github.com/luracksss/roblox-sale-watcher/releases/latest/download/Tagshelf.apk)**
and open it. Android will ask you to allow installs from your browser the first time.

Every push rebuilds the app and replaces that release. New builds install over old ones and keep your saved tags.
Requires Android 8.0 or newer and a phone with NFC.

## Adding tags without scanning

Tap **Add** on the shelf (or share a link or text to Tagshelf from any app) and paste:

- **A GitHub link** to a repository, folder or single file. Tagshelf lists every NFC file in it
  (`.bin` dumps and Flipper Zero `.nfc` files). Add them one at a time or all at once.
- **Your own NFC data**: Flipper `.nfc` text, a hex dump (with or without `Page N:` labels), a Base64 dump, or raw NDEF bytes.

Anything Tagshelf can't read as NFC data shows **Not a NFC!**

## What it does

| Tag | Save | Copy to a tag | Phone acts as it |
| --- | --- | --- | --- |
| amiibo | Yes, full 540-byte dump, with name and picture | Onto a blank NTAG215, with your key file | No, see below |
| Links, text, Wi-Fi, contact stickers (NDEF) | Yes | Onto any NDEF tag big enough | Yes |
| NTAG / Ultralight chips | Yes, raw memory | Their NDEF content | If they hold NDEF content |
| MIFARE Classic (door, hotel, gym) | Sectors that open with common keys | No | No |
| Bank and transit cards | Serial number only | No | No |

**Why a phone can't be an amiibo.** Android can only imitate ISO-DEP (Type 4) cards. amiibo are NTAG215 chips,
and the Switch, Wii U and 3DS check for that exact chip, so no Android app can make the phone itself work as an amiibo.
The workaround is to write saved amiibo onto blank NTAG215 cards or stickers, which work like the real thing.

**Key file.** Writing amiibo copies needs Nintendo's key file (`key_retail.bin`, or `locked-secret.bin` plus
`unfixed-info.bin`). It isn't included. Add your own in Settings.

**Phone tag mode.** Turn on "Phone acts as this tag" on any tag with links or text. Other phones and NFC readers
that tap yours will read that content, with the screen on, even when Tagshelf is closed.

## Build it yourself

Open the `nfc-shelf` folder in Android Studio, or run `./gradlew assembleRelease`.

Builds are signed with `signing/sideload.jks`, a key kept in this public repo so every build can update the last one.
That's fine for installing your own app, but anyone could sign an APK with it, so only install Tagshelf from this
repository's releases. To use a private key, set `TAGSHELF_KEYSTORE`, `TAGSHELF_KEYSTORE_PASSWORD`,
`TAGSHELF_KEY_ALIAS` and `TAGSHELF_KEY_PASSWORD`.

## Credits

- amiibo encryption follows [amiitool](https://github.com/socram8888/amiitool) (MIT) and the write sequence
  follows [TagMo](https://github.com/HiddenRamblings/TagMo).
- amiibo names and pictures come from [AmiiboAPI](https://www.amiiboapi.com).
- GitHub links are read with GitHub's public API (60 lookups an hour without an account) and `raw.githubusercontent.com`.
- Fonts: Bricolage Grotesque and JetBrains Mono, both under the SIL Open Font License.
