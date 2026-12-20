# Lauschbot Cards — Design Spec

Home Assistant add-on repository for managing NFC audiobook/music cards with Music Assistant.

## Goals

- German-language Ingress UI to list, add, edit, delete, search, and test NFC cards
- Persist rich UI metadata in `/data/cards.json`
- Live-sync playable fields into HA script `sequence[0].variables.karten` (no HA restart)
- Resolve Music Assistant deep links / URIs into title, media_id, media_type, cover, abs_item_id
- Public repo: no secrets, LAN IPs, or personal card data committed

## Repository layout

```
repository.yaml
README.md
lauschbot_cards/
  config.yaml      # add-on manifest + options schema
  Dockerfile
  run.sh
  DOCS.md
  requirements.txt
  app/             # FastAPI application
  static/          # vanilla HTML/CSS/JS (relative URLs only)
tests/             # pytest
```

Architectures: `aarch64`, `amd64`. Ingress port `8099`, panel title `Hörbuch-Karten`.

## Options (`/data/options.json`)

| Key | Type | Default |
|-----|------|---------|
| `ma_url` | str | `""` |
| `ma_token` | password | `""` |
| `reader_entity` | str | `sensor.audiobookpal_reader_karten_uid` |
| `play_script` | str | `audiobookpal_karte_abspielen` |
| `player_entity` | str | `media_player.google_home_mini_wohn` |

## Components

1. **ma_parse** — Parse MA frontend hash URLs and raw URIs → `{provider, media_type, item_id, uri}`
2. **ma_client** — POST `{ma_url}/api` JSON-RPC (`music/item_by_uri` + type fallbacks); prefer `library://` URI
3. **ha_client** — Supervisor Core API with `SUPERVISOR_TOKEN` (states, script config, services)
4. **ha_sync** — Merge only `sequence[0].variables.karten`; preserve all other script keys
5. **storage** — Atomic read/write of `/data/cards.json`
6. **api** — FastAPI endpoints + cover proxy + static files with relative paths
7. **frontend** — Card list, add/edit form, import, search, Testen

## HA `karten` entry shape

- Audiobook: `{media_id, media_type, title, abs_item_id?}`
- Album / Playlist / Track: `{media_id, media_type, title}`

## Error handling

German error messages for unreachable/misconfigured HA or MA. Storage writes are atomic; failed HA sync does not leave a half-written `cards.json`.

## Non-goals

- Not a Grok Build web app
- No Node build toolchain
- No committed secrets or personal data
