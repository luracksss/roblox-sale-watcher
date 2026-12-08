# Archive Sniper

Finds underpriced archive pieces (Undercover, Number (N)ine, Swear London, Dior Homme, Craig Morrison
and his bug bags, and any brand you add) on Japanese and US resale sites. It checks each listing against what
the same brand and item type actually sold for.

Every 15 minutes, GitHub Actions:

1. searches **Yahoo! Auctions**, **Yahoo! Flea Market** (Yahoo!フリマ), **Mercari Japan** and **Vinted US**
   for each brand's newest listings, plus Yahoo auctions that are about to end;
2. every few hours, collects **sold prices** from Yahoo! closed auctions and Mercari Japan;
3. drops junk and look-alikes (`アンダーカバー好きに`, `ナンバーナイン風`, "Undercover style", GU and Uniqlo collabs,
   shopping bags, perfume…), works out each piece's type, season (AW05, 03SS, 2006年秋冬) and whether it's archive;
4. scores every listing and saves the results to [`data/deals.json`](data/deals.json). The best new deals
   go to Discord if you set that up.

The website in [`/docs`](../docs/index.html) shows the deals, the market prices and a brand editor.

Vinted doesn't operate in Japan, and Yahoo has no US marketplace, so neither is included.

**Grailed, Mercari US and eBay are switched off.** From GitHub's servers they answer with a bot check
(Cloudflare's "Just a moment…" page, or eBay's error page) instead of results, so the scanner can't read them.
They're still in the code: run the scanner from your own computer (see the end of this page) and set them to
`true` under `sources` in [`brands.json`](brands.json) to try them there. Until then, deals are judged against
what the same pieces sold for in Japan.

## Set it up

1. **Merge this into `main`.** Scheduled scans only run from the default branch.
2. **Turn on the website:** *Settings → Pages → Build and deployment → Deploy from a branch → `main` / `docs` → Save*.
   It will be at `https://luracksss.github.io/roblox-sale-watcher/`.
3. **Discord alerts (optional):** *Settings → Secrets and variables → Actions → New repository secret*, name
   `ARCHIVE_DISCORD_WEBHOOK`, value = a Discord channel's webhook URL. Use a different channel from the Roblox watcher.

A scan can be started at any time: *Actions → Archive sniper → Run workflow*. With a token saved, the website's
**Scan now** button does the same.

## Brands

Edit them on the website's **Brands** tab, or in [`brands.json`](brands.json). For each brand:

| Field | What it does |
| --- | --- |
| `search_jp` | Searches for Yahoo! and Mercari Japan (`アンダーカバー`, `undercover`) |
| `search_en` | Searches for the US sites (Vinted US, and Mercari US, Grailed and eBay when they're on) |
| `match` | A title (or the site's brand tag) must contain one of these, so search noise is dropped |
| `exclude` | Skip titles with any of these (collabs, diffusion lines, cosmetics) |
| `archive_words` | Words that mark an archive piece (season names, `本人期`, `エディ期`) |
| `archive_until` | Seasons after this year aren't archive |
| `always_archive` | Everything from the brand counts as archive (Craig Morrison) |
| `yahoo_categories` | Yahoo! Auctions categories to search in: `23000` Fashion, `23140` Accessories & Watches. Undercover uses both, so car parts called アンダーカバー stay out. Leave it out to search everything. On the website: *Yahoo! Auctions: clothes and accessories only* |

The **Bug Bag** is Craig Morrison's latex bug bag, so it's its own entry (*Craig Morrison Bug Bag*) and the
Craig Morrison entry skips titles that say bug bag. That way bags are only compared with other bags.

English words match as whole words in any spelling: `number (n)ine` also matches `NUMBER (N)INE` and `numbernine`,
and `gu` doesn't match `gucci`. Japanese words match anywhere, ignoring spaces.

Saving from the website needs a [fine-grained GitHub token](https://github.com/settings/personal-access-tokens/new)
for this repository only, with **Contents: Read and write** and **Actions: Read and write**. It stays in your browser.
A saved change starts a scan by itself.

## How a deal is judged

- **You pay** (Japanese listings): item + shipping inside Japan when it isn't free + payment and proxy fees +
  shipping to the US for that kind of item + US import duty. US listings: item + shipping. Change the numbers
  under *settings → fees* (or on the Brands tab). The import duty default of 15% is a guess: set it to what you actually pay.
- **Sells for**: the median sold price for the same brand and item type, in US dollars. Grailed sales are used when
  there are at least `min_comps` of them, then other US sales (Mercari US, eBay), then Japanese sales (Yahoo! closed
  auctions, Mercari Japan). With Grailed, Mercari US and eBay off, that means Japanese sales. Change the order
  with `market_order` in the settings. Within each, when two or more sales share the listing's season (AW05 and so on),
  only those count. The **N Japan sales** link on each card lists them.
- **Tier**: what you pay ÷ what it sells for. At most 0.4 is **insane**, 0.6 **great**, 0.8 **good**. Against Japanese
  sales the listing's own price is compared, without shipping and fees, since the sales didn't include them either.
  Items of an unknown type (`other`) aren't scored.
- Yahoo! auction prices are the **current bid**, so they'll usually go up. Use *Buy now only* to hide auctions.
  Discord alerts for auctions only fire when the auction is about to end.

## Good to know

- Grailed sold prices, when it's on, come from the same search service grailed.com uses (Algolia). The scanner reads
  its public search key from grailed.com each time, so nothing is stored here.
- Titles are checked against other brands: a listing that names another brand first, or names several (keyword
  stuffing, like `wtaps neighborhood undercover`), is dropped unless it says it's a collab (`×`, `コラボ`, `別注`).
  On Mercari Japan, the item's brand tag has to be the brand too.
- Marketplaces don't like scripts. If one refuses GitHub's servers, its chip on the website turns red and the other
  sites carry on. Requests are spaced a few seconds apart per site, the scan stops asking a site that refuses it,
  and a site whose sold prices failed isn't asked again for two hours.
- Scraping is against most of these sites' terms. This is meant for your own low-volume use.
- Prices, fees and duties are estimates. Check the listing before you buy.

## Run it yourself

```
cd archive-sniper
pip install -r requirements.txt
python -m unittest discover -s tests   # offline checks
python -m sniper                       # a real scan → data/deals.json
```

To try the website locally with another data file, open `docs/index.html?data=<url of a deals.json>`.
