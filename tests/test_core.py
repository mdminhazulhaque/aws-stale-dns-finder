import pytest

from lib.analyzer import LIVE, STALE, UNKNOWN, build_report
from lib.config import ConfigError, load_config
from lib.dns_scanner import process_records
from lib.targets import parse

ALL = ['cloudfront', 'ec2', 'elbv2', 'globalaccelerator', 'lightsail']
LB = 'my-lb-1.us-west-2.elb.amazonaws.com'


def record(name, *targets, type_='A', set_identifier=None):
    return {'name': name, 'type': type_, 'set_identifier': set_identifier,
            'targets': list(targets)}


def check(records, endpoints=(), failures=(), regions=('us-west-2',)):
    resource = {'type': 't', 'id': 'i', 'name': 'n', 'region': 'r', 'profile': 'p'}
    rows = build_report({'records': records}, {
        'endpoints': {e: resource for e in endpoints}, 'failures': list(failures),
        'scope': {'adapters': ALL, 'regions': list(regions), 'profiles': ['p']}})
    return [row['status'] for row in rows]


def failure(adapter, region=None):
    return {'adapter': adapter, 'profile': 'p', 'region': region, 'error': 'ExpiredToken'}


@pytest.mark.parametrize('value, expected', [
    ('54.1.2.3', ('54.1.2.3', 'ip', None)),
    ('10.0.0.1', ('10.0.0.1', 'private-ip', None)),
    ('2600:1F14:0::1', ('2600:1f14::1', 'ip', None)),
    ('ec2-54-1-2-3.us-west-2.compute.amazonaws.com.', ('54.1.2.3', 'ip', None)),
    ('ec2-54-1-2-3.compute-1.amazonaws.com', ('54.1.2.3', 'ip', None)),
    ('dualstack.My-LB-1.us-west-2.elb.amazonaws.com.', (LB, 'loadbalancer', 'us-west-2')),
    ('n-1.elb.eu-west-1.amazonaws.com', ('n-1.elb.eu-west-1.amazonaws.com', 'loadbalancer',
                                         'eu-west-1')),
    ('a1.dualstack.awsglobalaccelerator.com', ('a1.dualstack.awsglobalaccelerator.com',
                                               'globalaccelerator', None)),
    ('d1.cloudfront.net.', ('d1.cloudfront.net', 'cloudfront', None)),
    ('s3-website-us-west-2.amazonaws.com.', ('s3-website-us-west-2.amazonaws.com', 's3', None)),
    ('_x.acm-validations.aws.', ('_x.acm-validations.aws', 'acm-validation', None)),
    ('cname.vercel-dns.com', ('cname.vercel-dns.com', 'external', None)),
])
def test_parse(value, expected):
    assert tuple(parse(value)) == expected


def test_process_records_keeps_all_values_and_sets():
    rows, skipped = process_records([
        {'Name': 'w.x.', 'Type': 'A', 'SetIdentifier': 'a', 'ResourceRecords': [{'Value': '1.1.1.1'}]},
        {'Name': 'w.x.', 'Type': 'A', 'SetIdentifier': 'b',
         'ResourceRecords': [{'Value': '2.2.2.2'}, {'Value': '3.3.3.3'}]},
        {'Name': '\\052.x.', 'Type': 'AAAA', 'AliasTarget': {'DNSName': LB}},
        {'Name': 'x.', 'Type': 'TXT', 'ResourceRecords': [{'Value': 'no'}]},
        {'Name': 'vpn.x.', 'Type': 'A', 'ResourceRecords': [{'Value': '4.4.4.4'}]},
        {'Name': 'm.x.', 'Type': 'CNAME', 'ResourceRecords': [{'Value': 'google.com'}]},
    ], 'vpn', 'google')
    assert [(r['name'], r['targets']) for r in rows] == [
        ('w.x', ['1.1.1.1']), ('w.x', ['2.2.2.2', '3.3.3.3']), ('*.x', [LB])]
    assert skipped == {'not A, AAAA, CNAME': 1, 'matches ignore_key': 1,
                       'matches ignore_value': 1}


def test_live_and_stale():
    records = [record('a.x', '54.1.1.1', '54.2.2.2'), record('b.x', LB.upper())]
    assert check(records, ['54.1.1.1', LB]) == [LIVE, STALE, LIVE]


@pytest.mark.parametrize('target', ['cname.vercel-dns.com', '_x.acm-validations.aws', '10.0.0.1',
                                    's3-website-us-west-2.amazonaws.com'])
def test_unsupported_targets_are_unknown(target):
    assert check([record('a.x', target)]) == [UNKNOWN]


def test_unscanned_region_is_unknown():
    assert check([record('a.x', LB)], regions=['eu-west-1']) == [UNKNOWN]


def test_failed_scan_is_unknown_not_stale():
    ip, lb = [record('a.x', '54.1.1.1')], [record('a.x', LB)]
    assert check(ip, failures=[failure('ec2', 'eu-west-1')]) == [UNKNOWN]
    assert check(ip, failures=[failure('cloudfront')]) == [STALE]
    assert check(lb, failures=[failure('elbv2', 'us-west-2')]) == [UNKNOWN]
    assert check(lb, failures=[failure('elbv2', 'eu-west-1')]) == [STALE]
    assert check(lb, failures=[failure('elbv2')]) == [UNKNOWN]


def test_same_zone_chains():
    assert check([record('w.x', 'x'), record('x', LB)], [LB]) == [LIVE, LIVE]
    assert check([record('w.x', 'x'), record('x', LB)]) == [STALE, STALE]
    assert check([record('a.x', 'b.x'), record('b.x', 'a.x')]) == [UNKNOWN, UNKNOWN]
    assert check([record('w.x', 'x'), record('x', LB, '54.1.1.1')], [LB])[0] == UNKNOWN


CONFIG = """[hostedzone]
hostedzoneid = /hostedzone/Z1
profile = Root
ignore_key = a%b
[search-profiles]
Org-Prod
[search-regions]
us-west-2
"""


def test_config_keeps_case_and_percent(tmp_path):
    path = tmp_path / 'c.ini'
    path.write_text(CONFIG)
    config = load_config(str(path))
    assert (config.zone_id, config.profiles, config.ignore_key) == ('Z1', ['Org-Prod'], 'a%b')


@pytest.mark.parametrize('old, new', [('a%b', '('), ('[search-regions]', ''),
                                      ('profile = Root', ''), ('[hostedzone]', 'junk')])
def test_bad_config(tmp_path, old, new):
    path = tmp_path / 'c.ini'
    path.write_text(CONFIG.replace(old, new))
    with pytest.raises(ConfigError):
        load_config(str(path))


def test_example_config_is_valid():
    config = load_config('config.example.ini')
    assert (config.ignore_key, config.ignore_value) == ('', '')


def test_old_search_adapters_section_is_ignored(tmp_path):
    path = tmp_path / 'c.ini'
    path.write_text(CONFIG + '[search-adapters]\nec2\n')
    assert load_config(str(path)).resource_scope['adapters'] == ALL


def test_verification_records_are_skipped_unless_checkable():
    def cname(name, value):
        return {'Name': name, 'Type': 'CNAME', 'ResourceRecords': [{'Value': value}]}
    rows, skipped = process_records([
        cname('_ab.x.', '_cd.acm-validations.aws.'),
        cname('k._domainkey.x.', 'k.dkim.amazonses.com'),
        cname('_app.x.', LB),
        cname('my_app.x.', 'cname.vercel-dns.com'),
        cname('vpn.x.', '54.1.1.1')])
    assert [r['name'] for r in rows] == ['_app.x', 'my_app.x', 'vpn.x']
    assert skipped == {'verification record': 2}
