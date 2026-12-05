# Place search

TerraPulse answers place lookups in two layers.

## 1. Local gazetteer (default)

`backend/app/services/gazetteer.py` loads `backend/data/gazetteer/nigeria-gazetteer.json.gz`
once per process (~65k rows, ~1.5 MB compressed) and indexes it twice: an exact-name map and a
token-prefix map. A query is answered in single-digit milliseconds, which is what makes the
typeahead feel instant and keeps working when the network does not.

- **Coverage**: every Nigerian state, state capital, LGA seat, town, ward, district and named
  locality in the GeoNames NG dump — 63,997 places, all 36 states plus the FCT.
- **Ranking**: `0.58 × match quality + 0.27 × feature importance + 0.15 × log(population)`,
  minus a small penalty when a result only *contains* the query. So "Lagos" returns the city,
  not Lagos State, and "Wuse" returns Wuse in the FCT rather than Sabon Wuse in Niger.
- **Typo tolerance**: bounded Levenshtein, and only as a rescue path — it never outranks an
  exact or prefix match. "Kotangora" still finds Kontagora.
- **Determinism**: ties break down to the GeoNames id, so namesakes in different states keep a
  stable order between keystrokes.
- **Nearest place**: `GET /api/v1/geocode/nearest?lat&lon` labels a dropped pin or a raw GPS fix
  offline, giving priority to larger settlements within a few kilometres.

## 2. Nominatim fallback

Street-level queries ("12 Aba Road", "Wuse Market", a leading house number) and empty local
results fall through to OpenStreetMap Nominatim via `app/services/geocode.py`, which enforces
the 1 req/s policy limit and caches responses. If the remote geocoder is down or throttled the
request still succeeds with whatever the local index returned.

Both layers return the same `GeocodeResult` shape; gazetteer rows additionally populate
`state`, `population`, `elevation_m` and `score`.

## Regenerating the dataset

```bash
curl -O https://download.geonames.org/export/dump/NG.zip
unzip NG.zip          # -> NG.txt (TSV, no header, 19 columns)
```

Keep feature codes PPLC, PPLA*, PPL, PPLX, PPLL, ADM1-3, ADMD; drop ADM rows that duplicate a
populated place of the same name; map `admin1` codes to state names from the ADM1 rows; then
JSON-dump with keys `id, n, a, lat, lon, c, s, a1, p, e, alt`, sort by name, and gzip. The file
must stay under ~2 MB.

## Attribution

Place data © [GeoNames](https://www.geonames.org/), licensed
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Registered in the provenance panel
as source `geonames_ng`. Nominatim data © OpenStreetMap contributors, ODbL.
