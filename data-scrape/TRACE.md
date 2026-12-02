### 2026-12-01T14:03:13Z scrape_craigslist
- searches: sub, roo_sublet (limit=4)
- postings: 8; saved 8, already had 0, failed 0

### 2026-12-01T14:14:39Z fetch_reference
- campuses: 14
- mbta_stations: 0
- zcta_centroids: 537
- zori_boston: 161

### 2026-12-01T14:20:09Z build_dataset
- rows: 8
- active: 8
- by_source: {'craigslist': 8}
- by_origin: {'live': 8}
- with_price: 8
- with_dates: 5
- with_gender_pref: 0
- possible_crossposts: 0
- portal_crawl_day: 
- craigslist_crawl_day: 2026-12-01
- partial_crawl: True

### 2026-12-01T14:21:29Z build_dataset
- rows: 8
- active: 8
- by_source: {'craigslist': 8}
- by_origin: {'live': 8}
- with_price: 8
- with_dates: 5
- with_gender_pref: 0
- possible_crossposts: 0
- portal_crawl_day: 
- craigslist_crawl_day: 2026-12-01
- partial_crawl: True

### 2026-12-01T14:29:21Z scrape_wayback
- sources: ['portals', 'craigslist'], min_year=2019, limit=4
- captures: 26; results: {'not_sublet': 22, 'ok': 3, 'no_posting': 1}

### 2026-12-01T14:29:32Z build_dataset
- rows: 11
- active: 8
- by_source: {'craigslist': 11}
- by_origin: {'live': 8, 'wayback': 3}
- with_price: 11
- with_dates: 7
- with_gender_pref: 1
- possible_crossposts: 0
- portal_crawl_day: 
- craigslist_crawl_day: 2026-12-01
- partial_crawl: True

### 2026-12-01T14:29:55Z build_dataset
- rows: 11
- active: 8
- by_source: {'craigslist': 11}
- by_origin: {'live': 8, 'wayback': 3}
- with_price: 11
- with_dates: 7
- with_gender_pref: 1
- possible_crossposts: 0
- portal_crawl_day: 2026-12-01
- craigslist_crawl_day: 2026-12-01
- partial_crawl: True

### 2026-12-01T14:35:24Z scrape_portals
- hosts: aptsearch.northeastern.edu, offcampus.bu.edu, offcampus.tufts.edu, offcampushousing.bc.edu, offcampushousing.suffolk.edu, offcampus.massart.edu (limit=3)
- unique listings indexed: 16; saved 16, already had 0, failed 0

### 2026-12-01T15:27:25Z scrape_craigslist
- searches: sub, roo_sublet (limit=None)
- postings: 330; saved 322, already had 8, failed 0

### 2026-12-01T15:36:25Z build_dataset
- rows: 353
- active: 345
- by_source: {'craigslist': 333, 'portal': 20}
- by_origin: {'live': 346, 'wayback': 7}
- with_price: 348
- with_dates: 238
- with_gender_pref: 22
- possible_crossposts: 0
- portal_crawl_day: 2026-12-01
- craigslist_crawl_day: 2026-12-01
- partial_crawl: True

### 2026-12-01T15:38:02Z build_dataset
- rows: 354
- active: 345
- in_boston_area: 281
- active_in_boston_area: 273
- by_source: {'craigslist': 333, 'portal': 21}
- by_origin: {'live': 346, 'wayback': 8}
- with_price: 349
- with_dates: 239
- with_gender_pref: 22
- possible_crossposts: 0
- portal_crawl_day: 2026-12-01
- craigslist_crawl_day: 2026-12-01
- partial_crawl: True

### 2026-12-01T15:53:34Z scrape_portals
- hosts: aptsearch.northeastern.edu, offcampus.bu.edu, offcampus.tufts.edu, offcampushousing.bc.edu, offcampushousing.suffolk.edu, offcampus.massart.edu (limit=3)
- unique listings indexed: 15; saved 4, already had 11, failed 0

### 2026-12-01T17:41:30Z scrape_portals
- hosts: aptsearch.northeastern.edu, offcampus.bu.edu, offcampus.tufts.edu, offcampushousing.bc.edu, offcampushousing.suffolk.edu, offcampus.massart.edu (limit=None)
- unique listings indexed: 191; saved 171, already had 20, failed 0

### 2026-12-01T19:49:19Z build_dataset
- rows: 977
- active: 515
- in_boston_area: 903
- active_in_boston_area: 443
- by_source: {'craigslist': 764, 'portal': 213}
- by_origin: {'live': 521, 'wayback': 456}
- with_price: 968
- with_dates: 752
- with_gender_pref: 54
- possible_crossposts: 0
- portal_crawl_day: 2026-12-01
- craigslist_crawl_day: 2026-12-01
- partial_crawl: False

### 2026-12-01T19:51:25Z build_dataset
- rows: 983
- active: 520
- in_boston_area: 909
- active_in_boston_area: 448
- by_source: {'craigslist': 769, 'portal': 214}
- by_origin: {'live': 521, 'wayback': 462}
- with_price: 974
- with_dates: 756
- with_gender_pref: 55
- possible_crossposts: 0
- portal_crawl_day: 2026-12-01
- craigslist_crawl_day: 2026-12-01
- partial_crawl: False

### 2026-12-01T20:38:38Z scrape_wayback stopped early
- Both Wayback runs stopped by team decision (archive throttling slowed them to ~2 pages/min).
- Portal archive: stopped at 1,295 of ~1,844 captures; Craigslist archive: stopped at ~670 of 1,457. Rerunning scrape_wayback.py resumes where they stopped.

### 2026-12-01T20:40:44Z build_dataset
- rows: 1095
- active: 520
- in_boston_area: 1021
- active_in_boston_area: 448
- by_source: {'craigslist': 879, 'portal': 216}
- by_origin: {'wayback': 574, 'live': 521}
- with_price: 1086
- with_dates: 844
- with_gender_pref: 59
- possible_crossposts: 0
- portal_crawl_day: 2026-12-01
- craigslist_crawl_day: 2026-12-01
- partial_crawl: False

