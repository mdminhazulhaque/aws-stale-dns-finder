import csv
import io
import json

import boto3
import pytest
from click.testing import CliRunner

import app as cli
from adapters import ADAPTERS
from adapters.ec2 import EC2Adapter

CONFIG = """[hostedzone]
hostedzoneid = Z1
profile = root
[search-profiles]
{profiles}
[search-regions]
us-west-2
"""
RESOURCE = {'type': 'instance', 'id': 'i', 'name': 'n', 'region': 'us-west-2'}


class FakeSession:
    """Each profile owns one IP. Profile 'expired' fails on every call."""

    def __init__(self, profile_name=None):
        self.profile = profile_name

    def get_partition_for_region(self, region):
        return 'aws'

    def get_available_regions(self, service, partition_name):
        return ['us-west-2']

    def client(self, service, **kwargs):
        return self.profile


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(boto3, 'Session', FakeSession)
    monkeypatch.setattr(cli, 'scan_records', lambda config: ([
        {'name': f'{n}.x', 'type': 'A', 'set_identifier': None, 'targets': [ip]}
        for n, ip in (('a', '54.0.0.1'), ('b', '54.0.0.2'))], {'verification record': 3}))

    def scan(self, clients, region):
        if clients['ec2'] == 'expired':
            raise RuntimeError('ExpiredToken')
        return {{'one': '54.0.0.1', 'one-again': '54.0.0.1', 'two': '54.0.0.2'}[clients['ec2']]: RESOURCE}

    for adapter in ADAPTERS.values():
        monkeypatch.setattr(type(adapter), 'scan', lambda self, clients, region: {})
    monkeypatch.setattr(EC2Adapter, 'scan', scan)

    def write(name, *profiles):
        (tmp_path / name).write_text(CONFIG.format(profiles='\n'.join(profiles)))

    def invoke(*args):
        return CliRunner().invoke(cli.app, args)

    invoke.write = write
    return invoke


def statuses(result):
    return [row['status'] for row in json.loads(result.stdout)]


def test_configs_do_not_share_caches(run):
    run.write('config.a.ini', 'one', 'two')
    run.write('config.b.ini', 'one')
    for name in ('config.a.ini', 'config.b.ini'):
        assert run('-c', name, 'scan-dns').exit_code == 0
        assert run('-c', name, 'scan-resources').exit_code == 0
    assert statuses(run('-c', 'config.a.ini', 'report', '-o', 'json')) == ['LIVE', 'LIVE']
    assert statuses(run('-c', 'config.b.ini', 'report', '-o', 'json')) == ['LIVE', 'STALE']
    run('-c', 'config.a.ini', 'clear-data')
    assert run('-c', 'config.a.ini', 'report').exit_code == 1
    assert run('-c', 'config.b.ini', 'report').exit_code == 0


def test_symlinked_default_config_shares_cache(run, tmp_path):
    run.write('config.a.ini', 'one')
    (tmp_path / 'config.ini').symlink_to('config.a.ini')
    run('scan-dns')
    assert (tmp_path / 'config.a.dns.cache.json').exists()


def test_failed_scan(run):
    run.write('config.ini', 'one', 'expired')
    run('scan-dns')
    scan = run('scan-resources')
    assert scan.exit_code == 1 and 'ExpiredToken' in scan.stderr
    report = run('report', '-o', 'json', '--exit-code')
    assert statuses(report) == ['LIVE', 'UNKNOWN']
    assert report.exit_code == 3


def test_formats_filter_and_exit_code(run):
    run.write('config.ini', 'one')
    run('scan-dns')
    run('scan-resources')
    assert run('report').exit_code == 0
    assert run('report', '--exit-code').exit_code == 2
    rows = list(csv.DictReader(io.StringIO(run('report', '-o', 'csv', '--stale-only').stdout)))
    assert [r['record'] for r in rows] == ['b.x']
    assert '❌' in run('report').stdout


def test_scan_summaries(run, tmp_path):
    run.write('config.ini', 'one', 'one-again')
    path = tmp_path / 'config.ini'
    path.write_text(path.read_text().replace('us-west-2', 'us-west-1\nus-west-2'))
    dns = run('scan-dns').stdout
    assert 'Skipped 3 records (verification record)' in dns
    assert 'Found 5 records, saved 2, skipped 3' in dns
    resources = run('scan-resources').stdout
    assert resources.count('Skipped lightsail in us-west-1') == 1
    assert 'Found 4 endpoints with ec2' in resources
    assert 'Found 4 endpoints, saved 1, skipped 3 duplicates' in resources


def test_changed_config_needs_a_new_scan(run):
    run.write('config.ini', 'one')
    run('scan-dns')
    run('scan-resources')
    run.write('config.ini', 'one', 'two')
    result = run('report')
    assert result.exit_code == 1 and 'different settings' in result.stderr


def test_missing_config_and_cache_are_clean_errors(run):
    result = run('scan-dns')
    assert result.exit_code == 1 and 'Config file not found' in result.stderr
    run.write('config.ini', 'one')
    result = run('report')
    assert result.exit_code == 1 and 'scan-dns' in result.stderr
