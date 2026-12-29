"""Compare DNS records with the AWS endpoints that were found."""

from typing import Dict, List, Optional, Tuple

from adapters import ADAPTERS

from .targets import CHECKED_KINDS, Target, parse

LIVE = 'LIVE'
STALE = 'STALE'
UNKNOWN = 'UNKNOWN'


def build_report(dns: dict, resources: dict) -> List[dict]:
    """Return one row per record value, each LIVE, STALE or UNKNOWN."""
    return _Analyzer(dns, resources).rows()


class _Analyzer:
    def __init__(self, dns: dict, resources: dict):
        self.records = dns['records']
        self.endpoints = resources['endpoints']
        self.failures = resources['failures']
        self.scope = resources['scope']
        self.by_name: Dict[str, List[dict]] = {}
        for record in self.records:
            self.by_name.setdefault(record['name'], []).append(record)

    def rows(self) -> List[dict]:
        rows = []
        for record in self.records:
            for value in record['targets']:
                target = parse(value)
                status, resource, reason = self._check(target, record['type'],
                                                       frozenset([record['name']]))
                resource = resource or {}
                rows.append({
                    'record': record['name'],
                    'record_type': record['type'],
                    'set_identifier': record['set_identifier'],
                    'target': target.key,
                    'status': status,
                    'type': resource.get('type', target.kind),
                    'region': resource.get('region') or target.region,
                    'name': resource.get('name'),
                    'profile': resource.get('profile'),
                    'reason': reason,
                })
        return rows

    def _check(self, target: Target, record_type: str,
               seen: frozenset) -> Tuple[str, Optional[dict], str]:
        if target.key in self.endpoints:
            return LIVE, self.endpoints[target.key], ''
        if target.key in self.by_name:
            return self._follow(target, record_type, seen)

        if target.kind not in CHECKED_KINDS:
            return UNKNOWN, None, f"{target.kind} targets are not checked"
        if target.region and target.region not in self.scope['regions']:
            return UNKNOWN, None, f"region {target.region} was not scanned"
        if self._scan_failed(target):
            return UNKNOWN, None, 'a scan that could contain it failed'
        return STALE, None, 'not found in the scanned accounts and regions'

    def _follow(self, target: Target, record_type: str,
                seen: frozenset) -> Tuple[str, Optional[dict], str]:
        """Give a record that points at another record in the zone that record's status."""
        if target.key in seen:
            return UNKNOWN, None, 'record loop'
        records = self.by_name[target.key]
        records = [r for r in records if r['type'] == record_type] or records
        results = [self._check(parse(value), record_type, seen | {target.key})
                   for record in records for value in record['targets']]
        if len({status for status, _, _ in results}) > 1:
            return UNKNOWN, None, f"{target.key} has targets with different statuses"
        status, resource, reason = results[0]
        return status, resource, f"via {target.key}" + (f": {reason}" if reason else '')

    def _scan_failed(self, target: Target) -> bool:
        return any(target.kind in ADAPTERS[f['adapter']].kinds
                   and (not target.region or not f['region'] or f['region'] == target.region)
                   for f in self.failures)
