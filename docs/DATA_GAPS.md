# IPL handbook data coverage

This inventory describes the bundled data build verified on 4 December 2026.

| IPL season | Matches | Regulation deliveries | Recorded players | Venues | Sold prices |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2022 | 74 | 17,912 | 190 | 6 | 1 |
| 2023 | 74 | 17,863 | 209 | 12 | 2 |
| 2024 | 74 | 17,103 | 208 | 13 | 1 |
| 2025 | 74 | 17,275 | 202 | 13 | 1 |
| 2026 | 74 | 17,523 | 202 | 13 | 2 |

## Cricsheet and computed tables

- The IPL archive supplies 367 match records, including available date, venue,
  city, teams, toss, margin, award, stage, officials and ball-by-ball records.
  Three 2024 match-only additions bring the total to 370 matches. The official
  reports say those fixtures were abandoned without a ball. Missing toss,
  player and official fields are null. Other no-results may have partial
  innings and are listed in the validation report. [Cricsheet downloads](https://cricsheet.org/downloads/) ·
  [Match 63](https://www.iplt20.com/news/article/tata-ipl-2024-match-63-gt-vs-kkr-match-report) ·
  [Match 66](https://www.iplt20.com/news/article/tata-ipl-2024-match-66-srh-vs-gt-match-report) ·
  [Match 70](https://www.iplt20.com/news/article/tata-ipl-2024-match-70-rr-vs-kkr-match-report)
- Registry IDs join players across matches and seasons. Aliases retain
  distinct players if the display names collide. Match squads describe
  participants recorded in the source, including substitutions where present.
  Registered franchise squad members who never appeared may be absent.
  Impact Player annotations depend on explicit replacements in Cricsheet.
- Regulation deliveries supply player batting, bowling, fielding, phase,
  venue and matchup aggregates. Venue and matchup samples remain sparse at
  some grounds. Individual matchups require 24 balls in a season. Phase rows
  include sample size and confidence. Super Over deliveries are stored and
  excluded from regulation statistics.
- Standings use league fixtures and NRR adjustments for short chases, all-outs
  and DLS. The ten 2026 rows match the official reference captured in
  `data/history/standings_reference.csv`. Other seasons have reconciliation
  checks, with no captured official standings reference. [IPL standings](https://www.iplt20.com/points-table) ·
  [Playing conditions](https://www.iplt20.com/playing-conditions)
- Champions and runners-up come from the finals. Runs and wickets leaders
  come from the season table, with statistical ties retained. Official cap
  tiebreaks and independent references for every year remain unverified.
- Cricsheet does not identify batting hand, bowling type, country or overseas
  status. Verified 2026 auction-list metadata enriches 207 linked identities
  for that season. Historical handedness and bowling-style splits are null
  or absent wherever that metadata is missing. Pace/spin venue economy is
  based on the classified subset.

## Official supplements

- `auctions.csv` holds seven sold prices seen on official IPL auction pages,
  across all five years. Full sold and unsold lists are absent. The 369 2026
  reserve-price entries from the existing project CSV are stored separately.
  Seven sales do not support a comprehensive comparison of market prices.
  [2022 auction](https://www.iplt20.com/auction/2022) ·
  [2023 auction](https://www.iplt20.com/auction/2023) ·
  [2024 auction](https://www.iplt20.com/auction/2024) ·
  [2025 auction](https://www.iplt20.com/auction/2025) ·
  [2026 auction](https://www.iplt20.com/auction/2026)
- `retentions.csv` has 79 registry-linked 2027 retention rows from the
  existing franchise data. The rest of the published 2027 snapshot remains
  in the original auction input. Season 2022–2026 retention, release and trade
  records and 2027 auction outcomes are absent from the historical tables.
  [Official 2027 retentions](https://www.iplt20.com/news/article/tata-ipl-2027-player-retentions-announced)
- `awards.csv` adds the verified 2022 Emerging Player and 2024 MVP. Remaining
  Emerging Player and tournament MVP awards are absent from the historical
  dataset. [2022 Emerging Player](https://www.iplt20.com/videos/s-ipl-2022-emerging-player-award-umran-malik-hh8j2h) ·
  [2024 MVP](https://www.iplt20.com/videos/s-tata-ipl-2024-most-valuable-player-sunil-narine-qjrtgl)

## Loading additional verified records

CSV headers in `data/history/` define the schemas. Common fields are
`source`, `source_url`, `retrieved_at`, `season` and `synthetic`. Include
the Cricsheet player ID where a player is named, the franchise code where
relevant, and a direct HTTPS source document or page. Use ISO dates and leave
unknown optional fields blank. The loader requires attribution, rejects
duplicate keys and invalid values, and preserves source records. Rebuild with
`make handbook validate-data`. The validation report is written to
`var/data-validation.md`.

The bundled Cricsheet ZIP is a season-filtered redistribution attributed to
[Cricsheet](https://cricsheet.org/) under the [Open Data Commons Attribution
License](https://cricsheet.org/licensing/). IPL supplemental rows store
attributed facts and links to their publications. Generated chapters state
database facts and carry `derived_from_stats` metadata.
