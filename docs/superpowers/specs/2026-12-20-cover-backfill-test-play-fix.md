# Cover backfill + test-play fix (v1.0.1)

## Problems

1. Imported HA cards always had empty `cover_url` because the script does not store covers, and nothing fetched them from Music Assistant after `ma_url`/`ma_token` were set.
2. `POST /api/test-play` returned **404** for imported cards whose UIDs still contained separators (`04:A1:…`). Lookup normalized the request UID but compared against the raw stored UID.

## Fixes

- **Cover backfill** (`app/covers.py`): resolve each card’s `media_id` via MA; persist filled `cover_url` values.
  - Startup: background task (non-blocking)
  - `POST /api/import-ha`: await backfill when MA is configured
  - `POST /api/refresh-covers` + UI button **Cover nachladen**
- **Cover extraction**: handle `metadata.images`, `image`, `proxy_id` → `/imageproxy/<id>`, relative paths
- **Cover proxy**: accept absolute `http(s)` and relative MA `/imageproxy/…` paths; forward `Authorization: Bearer` to `ma_url`
- **UID normalize**: import + refresh normalize separators; test-play compares normalized UIDs; frontend sends `media_id`/`media_type` with test-play
- **Version**: `1.0.0` → `1.0.1`
