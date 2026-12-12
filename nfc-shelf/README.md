# Tagshelf

An Android app that keeps your NFC tags on a shelf: scan amiibo, stickers, cards and key fobs,
then copy them onto other tags or have your phone answer as one.

## Get the app

1. Open **Actions → Tagshelf Android app** on GitHub, pick the latest green run and download **Tagshelf-apk**.
2. Unzip it on your phone and open `app-release.apk`. Android will ask you to allow installs from your browser or file manager the first time.

Requires Android 8.0 or newer and a phone with NFC.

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
The release build is signed with the debug key so it installs straight away; use your own keystore before publishing.

## Credits

- amiibo encryption follows [amiitool](https://github.com/socram8888/amiitool) (MIT) and the write sequence
  follows [TagMo](https://github.com/HiddenRamblings/TagMo).
- amiibo names and pictures come from [AmiiboAPI](https://www.amiiboapi.com).
- Fonts: Bricolage Grotesque and JetBrains Mono, both under the SIL Open Font License.
