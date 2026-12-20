# Lauschbot Cards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a production-ready Home Assistant add-on repository that manages NFC music/audiobook cards with Music Assistant and live HA script sync.

**Architecture:** FastAPI backend inside the add-on container talks to Music Assistant (HTTP JSON-RPC) and Home Assistant (Supervisor Core API). Vanilla static frontend uses relative URLs for Ingress. Cards persist in `/data/cards.json`; playable fields sync into script `karten`.

**Tech Stack:** Python 3.12, FastAPI, uvicorn, httpx, pydantic, pytest, vanilla HTML/CSS/JS, HA add-on Dockerfile on base-python Alpine.

## Global Constraints

- Public repo: no secrets, personal IPs, domains, or card data
- Relative frontend URLs only (`./api/...`, `./static/...`)
- Architectures: aarch64, amd64
- Ingress: port 8099, panel_icon mdi:nfc-variant, panel_title Hörbuch-Karten, homeassistant_api true
- German UI copy for user-facing messages
- Options: ma_url, ma_token, reader_entity, play_script, player_entity as specified

---

### Task 1: MA URL/URI parsing + UID helpers (TDD)

**Files:**
- Create: `lauschbot_cards/app/ma_parse.py`
- Create: `lauschbot_cards/app/uid.py`
- Create: `tests/test_ma_parse.py`
- Create: `tests/test_uid.py`
- Create: `lauschbot_cards/app/__init__.py`
- Create: `requirements.txt`, `requirements-dev.txt`, `pytest.ini`

**Produces:** `parse_ma_input(text) -> ParsedMaRef`, `normalize_uid(raw) -> str | None`, `is_present_uid(state) -> bool`

- [ ] Write failing parse/UID tests for all URL shapes in the spec
- [ ] Implement parsers
- [ ] Commit

### Task 2: HA karten merge/sync (TDD)

**Files:**
- Create: `lauschbot_cards/app/ha_sync.py`
- Create: `lauschbot_cards/app/models.py`
- Create: `tests/test_ha_sync.py`

**Produces:** `karten_entry_from_card(card)`, `merge_karten_into_script(script_config, karten_dict)`

- [ ] Write failing merge tests (preserve non-karten keys)
- [ ] Implement
- [ ] Commit

### Task 3: Storage + HA/MA clients + FastAPI (TDD)

**Files:**
- Create: `lauschbot_cards/app/storage.py`, `config.py`, `ha_client.py`, `ma_client.py`, `main.py`
- Create: `tests/test_api.py`, `tests/conftest.py`

**Produces:** REST API for cards CRUD, resolve, reader UID, import, test play, cover proxy

- [ ] Write failing API tests with httpx ASGITransport mocks
- [ ] Implement
- [ ] Commit

### Task 4: Frontend + add-on packaging + docs

**Files:**
- Create: `lauschbot_cards/static/{index.html,app.js,style.css}`
- Create: `lauschbot_cards/{config.yaml,Dockerfile,run.sh,DOCS.md}`
- Create: `repository.yaml`
- Modify: `README.md`

- [ ] German responsive UI with relative URLs
- [ ] Add-on manifest and Docker entrypoint
- [ ] Docs for repo install + ma_url/ma_token
- [ ] Commit

### Task 5: Verify + PR

- [ ] `pytest` all green
- [ ] Push branch, open PR via ManagePullRequest
