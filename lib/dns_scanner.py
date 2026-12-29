"""Read A, AAAA and CNAME records from a Route 53 hosted zone."""

import re
from collections import Counter
from typing import Iterable, List, Tuple

import boto3

from .config import Config
from .targets import CHECKED_KINDS, normalize_name, parse

RECORD_TYPES = ('A', 'AAAA', 'CNAME')


def scan_records(config: Config) -> Tuple[List[dict], Counter]:
    route53 = boto3.Session(profile_name=config.zone_profile).client('route53')
    pages = route53.get_paginator('list_resource_record_sets').paginate(
        HostedZoneId=config.zone_id)
    return process_records((record for page in pages for record in page['ResourceRecordSets']),
                           config.ignore_key, config.ignore_value)


def is_verification(name: str, value: str) -> bool:
    """
    True for DKIM, ACM validation and similar records.

    Their names have a label starting with "_", which hostnames can't have. Values
    that can be checked are kept, so this never hides a stale record.
    """
    return (any(label.startswith('_') for label in name.split('.'))
            and parse(value).kind not in CHECKED_KINDS)


def process_records(records: Iterable[dict], ignore_key: str = '',
                    ignore_value: str = '') -> Tuple[List[dict], Counter]:
    """Return the record sets to check, and how many were skipped for each reason."""
    result = []
    skipped: Counter = Counter()
    for record in records:
        if record['Type'] not in RECORD_TYPES:
            skipped[f"not {', '.join(RECORD_TYPES)}"] += 1
            continue
        if ignore_key and re.search(ignore_key, record['Name']):
            skipped['matches ignore_key'] += 1
            continue

        if 'AliasTarget' in record:
            values = [record['AliasTarget']['DNSName']]
        else:
            values = [r['Value'] for r in record.get('ResourceRecords', [])]
        values = [v for v in values if not is_verification(record['Name'], v)]
        reason = 'matches ignore_value' if values else 'verification record'
        if ignore_value:
            values = [v for v in values if not re.search(ignore_value, v)]

        if values:
            result.append({'name': normalize_name(record['Name']), 'type': record['Type'],
                           'set_identifier': record.get('SetIdentifier'), 'targets': values})
        else:
            skipped[reason] += 1
    return result, skipped
