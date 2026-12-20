# Lauschbot Home Assistant Add-on

Home-Assistant-Add-on-Repository zum Verwalten von **NFC-Hörbuch- und Musikkarten** mit [Music Assistant](https://www.music-assistant.io/).

Das Add-on **Hörbuch-Karten** bietet eine deutschsprachige Ingress-Oberfläche zum Anlegen, Bearbeiten, Suchen und Testen von Karten. Abspielbare Felder werden live in ein Home-Assistant-Script synchronisiert (kein HA-Neustart nötig).

## Repository hinzufügen

1. In Home Assistant: **Einstellungen → Add-ons → Add-on-Store**
2. Menü **⋮ → Repositoryen**
3. URL einfügen:

   `https://github.com/moritzewert/lauschbot-ha-addon`

4. Add-on **Hörbuch-Karten** installieren

Schnelllink: [Repository hinzufügen](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmoritzewert%2Flauschbot-ha-addon)

## Konfiguration (wichtig)

Nach der Installation unter **Konfiguration** setzen:

| Option | Beispiel / Hinweis |
|--------|--------------------|
| **ma_url** | `http://192.168.x.x:8095` — erreichbare Music-Assistant-Basis-URL |
| **ma_token** | Long-lived Token aus Music Assistant (Profil → Sicherheit) |
| **reader_entity** | z. B. `sensor.audiobookpal_reader_karten_uid` |
| **play_script** | z. B. `audiobookpal_karte_abspielen` |
| **player_entity** | z. B. `media_player.google_home_mini_wohn` |

Ausführliche Nutzungshinweise: [`lauschbot_cards/DOCS.md`](lauschbot_cards/DOCS.md)

## Funktionen

- Kartenliste mit Cover (proxied), Medientyp-Badge, UID, Notiz/Kartennummer
- Suche, Bearbeiten, Löschen, **Testen**, **Cover nachladen**
- Fehlende Cover automatisch von Music Assistant nachladen (Start, Import, manueller Button)
- **Aktuelle Karte übernehmen** vom NFC-Reader
- Music-Assistant-Links/URIs auflösen (`library://…`, Provider-URIs, Frontend-Hash-URLs inkl. Instanz-IDs wie `apple_music--…`)
- Persistenz in `/data/cards.json` + Sync von `sequence[0].variables.karten` im Play-Script

## Entwicklung

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m pytest -v
```

Architektur: FastAPI + uvicorn + httpx, Vanilla-HTML/CSS/JS (kein Node-Build). Unterstützte Architekturen: `aarch64`, `amd64`.

## Sicherheit

Dieses Repository ist öffentlich. Committe **keine** Tokens, LAN-IPs, Domains oder persönlichen Kartendaten. Alle Secrets gehören in die Add-on-Optionen.
