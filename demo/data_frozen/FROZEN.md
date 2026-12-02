# Frozen data snapshot

The demo build reads these files, not `data/processed/`, so training results don't change while
the scrapers keep running. Do not edit them. To use newer data, add a new dated snapshot next to
these files, update `CLAUDE.md` section 6.1, and regenerate the training data and models.

| File | Copied from | Source last modified | Rows | SHA-256 |
|---|---|---|---|---|
| `listings_2026-12-01.csv` | `data/processed/listings.csv` | 2026-12-01 14:51 EST | 983 | `9859760420c2a705f113ad649d9184014180a9e67c69fdee580d9ffd1d6e3d08` |
| `data_dictionary_2026-12-01.csv` | `data/processed/data_dictionary.csv` | 2026-12-01 14:51 EST | | |

Both are exact copies, made on 2026-12-01 at 15:30 EST.

Counts at freeze time:
- Usable (`in_boston_area` True and `price_outlier` False): 905
- Usable, active and priced: 443
- Of those, `room_type == private_room`: 409, of which 352 have `price_low` of $2,200 or less

Notes:
- Read `zip` as a string, so leading zeros are kept (`02120`, not `2120`).
- The file still contains `pref_gender`, `roommate_gender` and `lgbtq_friendly`, plus
  `address_street`, `url`, `title` and `description`. The loader must drop the first three, and
  the app must never show the last four (CLAUDE.md section 3, R-DATA-01).
- This is processed data, which `data/README.md` says can be shared. Raw pages stay in `data/raw/`
  and are never copied here.
