"""Normalise DNS targets and work out which kind of AWS endpoint they are."""

import ipaddress
import re
from typing import NamedTuple, Optional

EC2_HOST = re.compile(
    r'^ec2-(\d+)-(\d+)-(\d+)-(\d+)\.(?:.+\.)?compute(?:-1)?\.amazonaws\.com(?:\.cn)?$')
NLB_HOST = re.compile(r'\.elb\.([a-z0-9-]+)\.amazonaws\.com(?:\.cn)?$')
ELB_HOST = re.compile(r'\.([a-z0-9-]+)\.elb\.amazonaws\.com(?:\.cn)?$')
ESCAPE = re.compile(r'\\([0-7]{3})')

# Kinds that the adapters can find, so a missing target of this kind is stale.
CHECKED_KINDS = frozenset({'ip', 'loadbalancer', 'globalaccelerator', 'cloudfront'})


class Target(NamedTuple):
    key: str
    kind: str
    region: Optional[str] = None


def normalize_name(name: str) -> str:
    """Lowercase, drop the trailing dot and decode Route 53 escapes (\\052 is *)."""
    name = ESCAPE.sub(lambda m: chr(int(m.group(1), 8)), name)
    return name.strip().rstrip('.').lower()


def parse(value: str) -> Target:
    """Turn a raw record value into a lookup key, a kind and, if known, a region."""
    host = normalize_name(value)
    if host.startswith('dualstack.'):
        host = host[len('dualstack.'):]

    match = EC2_HOST.match(host)
    if match:
        host = '.'.join(match.groups())

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return Target(str(address), 'ip' if address.is_global else 'private-ip')

    match = NLB_HOST.search(host) or ELB_HOST.search(host)
    if match:
        return Target(host, 'loadbalancer', match.group(1))
    if host.endswith('.awsglobalaccelerator.com'):
        return Target(host, 'globalaccelerator')
    if host.endswith('.cloudfront.net'):
        return Target(host, 'cloudfront')
    if host.endswith('.acm-validations.aws'):
        return Target(host, 'acm-validation')
    if host.endswith(('.amazonaws.com', '.amazonaws.com.cn')):
        if '.execute-api.' in host:
            return Target(host, 'api-gateway')
        if re.search(r'(^|\.)s3[.-]', host):
            return Target(host, 's3')
        return Target(host, 'other-aws')
    return Target(host, 'external')
