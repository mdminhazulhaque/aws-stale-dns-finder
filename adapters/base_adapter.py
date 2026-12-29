from abc import ABC, abstractmethod
from typing import Any, Dict, FrozenSet, Iterator, List, Optional, Tuple


class BaseAdapter(ABC):
    """
    Finds the DNS endpoints and IPs of one AWS service.

    scan() must let AWS errors propagate. The scanner records them, so that a
    failed scan is never mistaken for an account without resources.
    """

    name: str                       # name used in [search-adapters]
    services: Tuple[str, ...]       # boto3 clients that scan() needs
    kinds: FrozenSet[str]           # target kinds (see lib/targets.py) it can find
    global_region: Optional[str] = None  # set for global services

    @property
    def is_global(self) -> bool:
        return self.global_region is not None

    def scan_regions(self, session: Any, regions: List[str]) -> List[str]:
        """Regions to scan, given the configured ones."""
        return [self.global_region] if self.global_region else regions

    @abstractmethod
    def scan(self, clients: Dict[str, Any], region: str) -> Dict[str, dict]:
        """Map each endpoint (lowercase hostname or IP) to a resource()."""

    @staticmethod
    def paginate(client: Any, operation: str, key: str) -> Iterator[dict]:
        for page in client.get_paginator(operation).paginate():
            yield from page.get(key) or []

    @staticmethod
    def resource(type_: str, id_: str, name: Optional[str], region: str) -> dict:
        return {'type': type_, 'id': id_, 'name': name, 'region': region}

    @staticmethod
    def find_name_tag(tags: Optional[List[dict]]) -> Optional[str]:
        return next((t.get('Value') for t in tags or [] if t.get('Key') == 'Name'), None)
