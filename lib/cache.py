"""JSON scan caches, stored next to the config file that produced them."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from .config import Config

SCAN_COMMANDS = {'dns': 'scan-dns', 'resources': 'scan-resources'}


class CacheError(Exception):
    """A cache is missing, unreadable or was made with other settings."""


class Cache:
    """One cache file per scan type and config, e.g. config.foo.dns.cache.json."""

    def __init__(self, config: Config):
        self.config = config

    def path(self, name: str) -> Path:
        return self.config.path.with_name(f"{self.config.path.stem}.{name}.cache.json")

    def _scope(self, name: str) -> dict:
        return self.config.dns_scope if name == 'dns' else self.config.resource_scope

    def write(self, name: str, data: dict) -> None:
        path = self.path(name)
        payload = {'scanned_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                   'scope': self._scope(name), **data}
        # Replace atomically so an interrupted scan can't leave half a file.
        temp = path.with_name(path.name + '.tmp')
        temp.write_text(json.dumps(payload, indent=4), encoding='utf-8')
        os.replace(temp, path)

    def read(self, name: str) -> dict:
        path = self.path(name)
        hint = f"Run '{SCAN_COMMANDS[name]}' with this config first."
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise CacheError(f"No {name} cache: {path.name}\n{hint}") from None
        except (OSError, ValueError) as e:
            raise CacheError(f"Cannot read {path.name}: {e}\n{hint}") from e
        if data.get('scope') != self._scope(name):
            raise CacheError(f"{path.name} was made with different settings.\n{hint}")
        return data

    def clear(self) -> List[str]:
        """Delete this config's caches and return the names of the deleted files."""
        removed = []
        for name in SCAN_COMMANDS:
            path = self.path(name)
            if path.exists():
                path.unlink()
                removed.append(path.name)
        return removed
