#!/usr/bin/env python3

__author__ = "Md. Minhazul Haque"
__version__ = "1.1.0"
__license__ = "MIT"

import csv
import io
import json
from collections import Counter

import click
from botocore.exceptions import BotoCoreError, ClientError
from tabulate import tabulate

from adapters import ADAPTERS
from lib.analyzer import LIVE, STALE, UNKNOWN, build_report
from lib.cache import Cache, CacheError
from lib.config import ConfigError, load_config
from lib.dns_scanner import scan_records
from lib.resource_scanner import scan_resources as scan_aws

ICONS = {LIVE: '✅', STALE: '❌', UNKNOWN: '❔'}
FIELDS = ['record', 'record_type', 'set_identifier', 'target', 'status', 'type', 'region',
          'name', 'profile', 'reason']


def log(message: str) -> None:
    """Print to stderr, which keeps the report on stdout clean."""
    click.echo(message, err=True)


def warn_failures(failures: list) -> None:
    for f in failures:
        where = f"{f['adapter']} / {f['profile']} / {f['region'] or 'all regions'}"
        log(f"⚠️  Scan failed: {where}: {f['error']}")


@click.group()
@click.version_option(__version__)
@click.option('-c', '--config', 'config_path', default='config.ini', show_default=True,
              help="Configuration file to use.")
@click.pass_context
def app(ctx, config_path):
    """Find Route 53 records that point to AWS resources that no longer exist."""
    ctx.obj = config_path


def open_config(config_path: str):
    try:
        return load_config(config_path)
    except ConfigError as e:
        raise click.ClickException(str(e)) from e


@app.command()
@click.pass_obj
def scan_dns(config_path):
    """Scan hosted zone DNS records."""
    config = open_config(config_path)
    click.echo(f"🔍 Scanning DNS records from {config.zone_id}")
    try:
        records, skipped = scan_records(config)
    except (BotoCoreError, ClientError) as e:
        raise click.ClickException(f"Cannot read the hosted zone: {e}") from e
    Cache(config).write('dns', {'records': records})
    for reason, count in skipped.items():
        click.echo(f"⏩ Skipped {count} records ({reason})")
    total = sum(skipped.values())
    click.echo(f"✅ Found {len(records) + total} records, saved {len(records)}, skipped {total}")


@app.command()
@click.pass_obj
def scan_resources(config_path):
    """Scan AWS resources with every adapter. Exits with 1 if any scan failed."""
    config = open_config(config_path)
    click.echo(f"🔍 Scanning AWS resources from {', '.join(config.profiles)}")
    result = scan_aws(config)
    Cache(config).write('resources', result)
    warn_failures(result['failures'])
    for name, region in result['skipped']:
        click.echo(f"⏩ Skipped {name} in {region} (not available there)")
    for name, count in result['found'].items():
        click.echo(f"📦 Found {count} endpoints with {name}")
    found, saved = sum(result['found'].values()), len(result['endpoints'])
    click.echo(f"✅ Found {found} endpoints, saved {saved}, skipped {found - saved} duplicates")
    if result['failures']:
        raise click.ClickException(
            f"{len(result['failures'])} scan(s) failed. "
            "The report will show affected records as UNKNOWN.")


@app.command()
@click.option('-o', '--output', type=click.Choice(['table', 'json', 'csv']), default='table',
              show_default=True, help="Report format.")
@click.option('--stale-only', is_flag=True, help="Only show stale records.")
@click.option('--exit-code', is_flag=True,
              help="Exit with 2 if any record is stale, or 3 if a scan had failed.")
@click.pass_context
def report(ctx, output, stale_only, exit_code):
    """Generate the stale DNS report."""
    cache = Cache(open_config(ctx.obj))
    try:
        dns, resources = cache.read('dns'), cache.read('resources')
    except CacheError as e:
        raise click.ClickException(str(e)) from e

    warn_failures(resources['failures'])
    rows = build_report(dns, resources)
    counts = Counter(row['status'] for row in rows)
    shown = [row for row in rows if row['status'] == STALE] if stale_only else rows

    if output == 'json':
        click.echo(json.dumps(shown, indent=2))
    elif output == 'csv':
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, FIELDS, lineterminator='\n')
        writer.writeheader()
        writer.writerows(shown)
        click.echo(buffer.getvalue(), nl=False)
    else:
        click.echo(tabulate(
            [[r['record'], r['record_type'], ICONS[r['status']], r['type'], r['region'],
              r['name'], r['target']] for r in shown],
            headers=['Record', 'DNS', 'Status', 'Type', 'Region', 'Name', 'Target'],
            disable_numparse=True))

    log(f"\n{counts[LIVE]} live, {counts[STALE]} stale, {counts[UNKNOWN]} unknown "
        f"(DNS scanned {dns['scanned_at']}, resources {resources['scanned_at']})")
    if exit_code and counts[STALE]:
        ctx.exit(2)
    if exit_code and resources['failures']:
        ctx.exit(3)


@app.command()
@click.pass_obj
def clear_data(config_path):
    """Delete the cached scans of this config."""
    removed = Cache(open_config(config_path)).clear()
    log('\n'.join(f"🧹 Deleted {name}" for name in removed) or "Nothing to delete")


if __name__ == "__main__":
    app()
