"""Collect AWS endpoints across profiles and regions in parallel."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import List

import boto3
from botocore.config import Config as BotoConfig

from adapters import ADAPTERS

from .config import Config

MAX_WORKERS = 8
BOTO_CONFIG = BotoConfig(connect_timeout=10, read_timeout=30,
                         retries={'mode': 'standard', 'max_attempts': 5})


def scan_resources(config: Config) -> dict:
    """Return the endpoints, the number found per adapter, and skipped and failed scans."""
    endpoints: dict = {}
    failures: List[dict] = []
    found_by: Counter = Counter({name: 0 for name in ADAPTERS})
    skipped = set()
    jobs = []

    def failed(adapter, profile, region, error):
        failures.append({'adapter': adapter, 'profile': profile, 'region': region,
                         'error': f"{type(error).__name__}: {error}"})

    # Creating clients from a session isn't thread-safe, so do that part serially.
    for profile in config.profiles:
        try:
            session = boto3.Session(profile_name=profile)
        except Exception as e:
            for name in ADAPTERS:
                failed(name, profile, None, e)
            continue
        for name, adapter in ADAPTERS.items():
            regions = adapter.scan_regions(session, config.regions)
            if not adapter.is_global:
                skipped.update((name, region) for region in set(config.regions) - set(regions))
            for region in regions:
                try:
                    clients = {service: session.client(service, region_name=region,
                                                       config=BOTO_CONFIG)
                               for service in adapter.services}
                except Exception as e:
                    failed(name, profile, region, e)
                else:
                    jobs.append((adapter, profile, region, clients))

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [(job, pool.submit(job[0].scan, job[3], job[2])) for job in jobs]
        for (adapter, profile, region, _), future in futures:
            try:
                found = future.result()
            except Exception as e:
                failed(adapter.name, profile, None if adapter.is_global else region, e)
            else:
                found_by[adapter.name] += len(found)
                for key, resource in found.items():
                    endpoints[key] = {**resource, 'profile': profile}

    return {'endpoints': endpoints, 'found': dict(found_by),
            'skipped': [list(s) for s in sorted(skipped)], 'failures': failures}
