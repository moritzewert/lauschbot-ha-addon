"""Load add-on options from Supervisor `/data/options.json`."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_OPTIONS = {
    "ma_url": "",
    "ma_token": "",
    "reader_entity": "sensor.audiobookpal_reader_karten_uid",
    "play_script": "audiobookpal_karte_abspielen",
    "player_entity": "media_player.google_home_mini_wohn",
}


@dataclass(frozen=True)
class Settings:
    ma_url: str
    ma_token: str
    reader_entity: str
    play_script: str
    player_entity: str
    data_dir: Path
    supervisor_token: str
    supervisor_core_api: str

    @property
    def cards_path(self) -> Path:
        return self.data_dir / "cards.json"


def load_settings(
    options_path: str | Path | None = None,
    data_dir: str | Path | None = None,
) -> Settings:
    path = Path(options_path or os.environ.get("OPTIONS_PATH", "/data/options.json"))
    options = dict(DEFAULT_OPTIONS)
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                options.update({k: loaded.get(k, options[k]) for k in options})
        except (OSError, json.JSONDecodeError):
            pass

    root = Path(data_dir or os.environ.get("DATA_DIR", "/data"))
    return Settings(
        ma_url=str(options.get("ma_url") or "").rstrip("/"),
        ma_token=str(options.get("ma_token") or ""),
        reader_entity=str(options.get("reader_entity") or DEFAULT_OPTIONS["reader_entity"]),
        play_script=str(options.get("play_script") or DEFAULT_OPTIONS["play_script"]).removeprefix(
            "script."
        ),
        player_entity=str(options.get("player_entity") or DEFAULT_OPTIONS["player_entity"]),
        data_dir=root,
        supervisor_token=os.environ.get("SUPERVISOR_TOKEN", ""),
        supervisor_core_api=os.environ.get(
            "SUPERVISOR_CORE_API", "http://supervisor/core/api"
        ).rstrip("/"),
    )
