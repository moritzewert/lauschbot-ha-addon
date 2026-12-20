# Hörbuch-Karten

Verwalte NFC-Karten für Hörbücher, Alben, Playlists und Titel mit **Music Assistant** und synchronisiere sie live in ein Home-Assistant-Script — ohne Neustart.

## Voraussetzungen

1. Home Assistant OS / Supervised mit Add-on-Store
2. [Music Assistant](https://www.music-assistant.io/) (Server erreichbar von der HA-Maschine)
3. Ein Script (Standard: `audiobookpal_karte_abspielen`), dessen `sequence[0].variables.karten` die Abspiellogik nutzt
4. Ein NFC-Reader-Entity, das die aktuelle Karten-UID als State liefert

## Installation

1. **Einstellungen → Add-ons → Add-on-Store → ⋮ → Repositoryen**
2. Repository hinzufügen: `https://github.com/moritzewert/lauschbot-ha-addon`
3. Add-on **Hörbuch-Karten** installieren und starten
4. Im Seitenmenü erscheint **Hörbuch-Karten** (Ingress)

## Konfiguration

| Option | Beschreibung |
|--------|--------------|
| `ma_url` | Basis-URL von Music Assistant, z. B. `http://192.168.1.10:8095` (ohne Slash am Ende) |
| `ma_token` | Long-lived Access Token aus Music Assistant (**Profil → Sicherheit**) |
| `reader_entity` | Entity-ID des NFC-Readers (UID als State) |
| `play_script` | Script-Entity ohne `script.`-Präfix |
| `player_entity` | Ziel-Player für den Button **Testen** |

### Music-Assistant-Token

1. Music Assistant öffnen
2. Profil → Sicherheit → Long-lived token erzeugen
3. Token in die Add-on-Option `ma_token` eintragen

## Nutzung

- **Neue Karte**: UID vom Reader übernehmen, Music-Assistant-Link einfügen → **Auflösen** → speichern
- **Import**: „Aus Home Assistant importieren“ lädt bestehende `karten`-Einträge aus dem Script und holt fehlende Cover von Music Assistant (wenn `ma_url`/`ma_token` gesetzt)
- **Cover nachladen**: füllt fehlende Cover nachträglich aus Music Assistant nach (auch automatisch im Hintergrund beim Start)
- **Testen**: startet `music_assistant.play_media` auf `player_entity` (Fallback: Play-Script)
- Cover-Bilder werden serverseitig über `./api/cards/{uid}/cover` (gespeicherte Karten) bzw. `./api/cover-preview/{preview_id}` (nach Auflösen) gestreamt — tokenisierte Upstream-URLs erscheinen nie im Browser oder in API-JSON
- UIDs werden kanonisch als Großbuchstaben-Hex-Bytepaare mit Bindestrichen gespeichert (`D1-77-9A-7B`); beim Start werden hyphenlose v1.0.1-UIDs migriert

## Daten

- UI-Metadaten (Cover-URL nur serverseitig, Notiz, Kartennummer, Quell-Link) liegen in `/data/cards.json`
- Abspielbare Felder (`media_id`, `media_type`, `title`, optional `abs_item_id`) werden unter hyphenierten UID-Keys in das HA-Script geschrieben

## Fehlerbehebung

- **„Music Assistant URL fehlt“** → `ma_url` setzen und Add-on neu starten
- **„Music Assistant Token fehlt“** → `ma_token` setzen
- **„Home Assistant API nicht erreichbar“** → prüfen, ob das Add-on läuft und `homeassistant_api` aktiv ist
- **„Keine Karte auf dem Leser“** → Karte auflegen; State darf nicht `unknown` / `unavailable` / leer sein
