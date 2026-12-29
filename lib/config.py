"""Load and validate the INI configuration."""

import configparser
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List

from adapters import ADAPTERS


class ConfigError(Exception):
    """The configuration file is missing or invalid."""


@dataclass(frozen=True)
class Config:
    path: Path
    zone_id: str
    zone_profile: str
    ignore_key: str
    ignore_value: str
    profiles: List[str]
    regions: List[str]

    @property
    def dns_scope(self) -> dict:
        """Settings that a DNS cache depends on."""
        return {'zone_id': self.zone_id, 'profile': self.zone_profile,
                'ignore_key': self.ignore_key, 'ignore_value': self.ignore_value}

    @property
    def resource_scope(self) -> dict:
        """Settings that a resource cache depends on."""
        return {'profiles': sorted(self.profiles), 'regions': sorted(self.regions),
                'adapters': sorted(ADAPTERS)}


def load_config(path: str) -> Config:
    # Follow symlinks so config.ini -> config.foo.ini shares config.foo.ini's cache.
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise ConfigError(f"Config file not found: {path}\n"
                          "Copy config.example.ini to config.ini, or pass --config <file>.")

    parser = configparser.ConfigParser(allow_no_value=True, interpolation=None)
    parser.optionxform = str  # AWS profile names are case-sensitive
    try:
        parser.read_string(resolved.read_text(encoding='utf-8'), source=str(path))
    except (configparser.Error, UnicodeDecodeError) as e:
        raise ConfigError(f"Cannot parse {path}: {e}") from e

    def entries(section: str) -> List[str]:
        if not parser.has_section(section) or not parser.options(section):
            raise ConfigError(f"{path}: section [{section}] is missing or empty")
        return parser.options(section)

    entries('hostedzone')
    zone = {k.lower(): (v or '').strip() for k, v in parser.items('hostedzone')}
    for key in ('hostedzoneid', 'profile'):
        if not zone.get(key):
            raise ConfigError(f"{path}: '{key}' is missing from [hostedzone]")
    for key in ('ignore_key', 'ignore_value'):
        try:
            re.compile(zone.get(key, ''))
        except re.error as e:
            raise ConfigError(f"{path}: '{key}' is not a valid regex: {e}") from e

    return Config(
        path=resolved,
        zone_id=zone['hostedzoneid'].replace('/hostedzone/', ''),
        zone_profile=zone['profile'],
        ignore_key=zone.get('ignore_key', ''),
        ignore_value=zone.get('ignore_value', ''),
        profiles=entries('search-profiles'),
        regions=[r.lower() for r in entries('search-regions')],
    )
