# Boston sublet listings — training data

Raw and processed data on Boston-area sublets: the **supply side** (sublets and what the sublessor
wants) for the matching model in the VGP spec sheet (Part B2, "Inventory Data"). The scripts that
produce it are in [`../data-scrape/`](../data-scrape/).

## What is in here

```
data/
  raw/                       exactly what was collected (re-parse from here, never edit)
    portals/live/<date>/     university portal listings: the portal's own listing JSON (contact fields dropped)
    portals/wayback/         archived portal listings (Internet Archive), sublets only
    portals/index/<date>/    which listing IDs each portal's "Sublets Only" search showed that day
    craigslist/live/<date>/  Craigslist posting pages (.html.gz) + .meta.json
    craigslist/wayback/      archived Craigslist sublet postings (.html.gz)
    craigslist/index/<date>/ which posting IDs each Craigslist search showed that day
    wayback_cdx/             cached Internet Archive index queries
    manifest.csv             one line per fetch: when, what URL, status, where it was saved
  interim/                   one parsed row per raw capture (portals.csv, craigslist.csv)
  processed/
    listings.csv             THE TRAINING TABLE: one row per listing
    data_dictionary.csv      every column explained
  reference/                 public context data (no scraping involved)
    campuses.csv             approximate main-campus coordinates (14 Boston-area schools)
    mbta_stations.csv        MBTA subway / light rail / commuter rail stations (MBTA V3 API)
    zcta_centroids.csv       Massachusetts ZIP centroids (Census 2020 Gazetteer)
    zori_boston.csv          Zillow Observed Rent Index by ZIP, Boston metro, monthly 2015+
    zcta_lookup_cache.json   cached Census geocoder ZIP lookups for Craigslist coordinates
```

## Sources

| Source | What it gives | How it is collected |
|---|---|---|
| University off-campus housing portals: Northeastern, BU, Tufts, Boston College, Suffolk, MassArt | Structured sublet listings: price and fees, exact sublet dates, beds and baths, sq ft, max occupants, amenities by category, pet policy, "convenient for" (undergrad / grad / faculty), walk / transit / bike / noise scores, nearby T stops | Browser (Playwright, visible Edge window), 6–10 s between pages |
| Craigslist Boston: "sublets & temporary" + "rooms & shares" searched for "sublet" | Price, coordinates, BR/Ba, sq ft, availability date, attribute list (private room/bath, laundry, furnished, parking, smoking, pets, AC, wheelchair), description | Headless browser, 4–8 s between pages |
| Internet Archive Wayback Machine | Past (expired) listings from both sources, captures from 2019 on | Public CDX index plus original-HTML snapshots, 3–5 s between requests |

The same room is often posted on several university portals at once. Portal listings share one ID
across sites, so each appears once, with every site it was seen on in `source_hosts`. A room
cross-posted on Craigslist and a portal gets `possible_duplicate_of` filled in.

## Key definitions

- **`is_active`**: the listing appeared on the most recent live crawl of its source **and** its
  sublet end date (if known) has not passed. `active_reason` says why it is True or False.
  Archived-only listings are always inactive. Re-run the scrapers to refresh it.
- **Prices**: `price_low` / `price_high` are monthly rent. `price_basis` says whether the price is
  for one room (`per_bedroom` / `per_room`) or the whole listing. Portal `price_all_in_*` include
  required monthly fees.
- **Sublessor preferences** (`pref_gender`, `roommate_gender`, `num_roommates`, `pref_no_smoking`,
  `pref_quiet`, `pref_clean`, `landlord_approval_required`, `price_negotiable`, `dates_flexible`, ...)
  are pulled from the listing text by transparent rules
  ([`preferences.py`](../data-scrape/preferences.py)). `pref_evidence` holds the exact text snippet
  behind each value, so every one can be checked. Blank means "not stated", not "no".
- **Amenity flags** (`furnished`, `laundry_in_unit`, `parking`, ...) are `True`, `False` only when
  the listing explicitly says so (e.g. "no parking", "unfurnished"), or blank when not mentioned.

## Privacy (R-PRIV)

- Contact names, phone numbers and agent details are dropped from saved portal JSON. Phone numbers
  and emails are removed from all descriptions in `interim/` and `processed/`.
- Unit numbers are removed from street addresses. Photos are not downloaded (only counted).
- `raw/craigslist/` keeps the original posting HTML so it can be re-parsed. Craigslist hides
  contact details behind a reply button, but a description can still contain a phone number. Treat
  `raw/` as internal: don't publish or commit it. Share `processed/listings.csv` instead.

## Known limitations

- **Only one side of the market.** There are no subletter profiles and no swipe or match outcomes.
  The matching model's demand side has to come from a survey, a pilot, or simulated profiles.
- **Archived portal pages are mostly from 2021.** Their prices are 2021 prices. Use `seen_date` and
  `zori_zip_month` / `price_to_zori` to adjust for market level.
- **Text-derived fields are rule-based.** They favour precision: they miss some preferences rather
  than invent them. Spot-check `pref_evidence` before relying on a field.
- `dist_*_mi` and `nearest_mbta_mi` are straight-line distances. `nearest_mbta_walk_min_est`
  assumes 26 minutes per straight-line mile.
- Craigslist's Boston search also returns posts from New York, New Hampshire, Connecticut and
  far suburbs. These are about 20% of Craigslist rows. **Filter on `in_boston_area == True`**
  (within 15 mi of downtown) for training, or use the distance columns for a tighter radius.
- Poster typos are flagged, not corrected. `dates_inconsistent` marks an end date before the
  start date; that end date is ignored when setting `is_active`. `price_outlier` marks a monthly
  price under $300 or over $8,000, such as a monthly rent entered under Craigslist's "daily"
  option. Exclude or check these rows before training.
- Collected for a non-commercial class project. Craigslist's terms of use restrict automated
  access, so keep volumes small and don't redistribute raw pages.

## Re-running

```
cd final-project/data-scrape
pip install -r requirements.txt && python -m playwright install chromium
python fetch_reference.py        # reference data (minutes)
python scrape_craigslist.py      # ~30 min
python scrape_portals.py         # ~35 min, opens an Edge window
python scrape_wayback.py         # 1-2 h, resumable
python build_dataset.py          # parse + combine -> processed/listings.csv
```
Every scraper skips what it already saved, so an interrupted run can simply be restarted. Each run
appends a summary to [`../data-scrape/TRACE.md`](../data-scrape/TRACE.md).
