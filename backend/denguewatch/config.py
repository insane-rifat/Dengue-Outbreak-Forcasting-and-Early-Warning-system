"""Load settings from config/settings.toml.

Paths in the file are relative to the project root (the folder that holds config/).
Set DENGUEWATCH_ROOT to point somewhere else, for example in tests.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def project_root() -> Path:
    env = os.environ.get("DENGUEWATCH_ROOT")
    if env:
        return Path(env).resolve()
    # backend/denguewatch/config.py -> project root is two levels above backend/
    return Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    root: Path
    raw: dict

    def section(self, name: str) -> dict:
        return self.raw.get(name, {})

    def path(self, key: str) -> Path:
        value = Path(self.raw["paths"][key])
        return value if value.is_absolute() else self.root / value

    @property
    def database_path(self) -> Path:
        override = os.environ.get("DENGUEWATCH_DB")
        return Path(override) if override else self.path("database")


@lru_cache(maxsize=None)
def get_settings() -> Settings:
    root = project_root()
    config_file = Path(os.environ.get("DENGUEWATCH_CONFIG", root / "config" / "settings.toml"))
    with open(config_file, "rb") as fh:
        raw = tomllib.load(fh)
    return Settings(root=root, raw=raw)


def reset_settings_cache() -> None:
    get_settings.cache_clear()
