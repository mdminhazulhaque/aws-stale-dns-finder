"""Run each adapter on real boto3 clients with stubbed, two-page responses."""

from datetime import datetime

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber

from adapters import ADAPTERS


def stub(service, *responses):
    client = boto3.client(service, region_name='us-west-2', aws_access_key_id='x',
                          aws_secret_access_key='x')
    stubber = Stubber(client)
    for operation, response in responses:
        stubber.add_response(operation, response)
    stubber.activate()
    return client


def types(data):
    return {key: value['type'] for key, value in data.items()}


def test_ec2():
    client = stub(
        'ec2',
        ('describe_addresses', {'Addresses': [
            {'PublicIp': '54.0.0.1', 'AllocationId': 'e1'},
            {'PublicIp': '54.0.0.2', 'AllocationId': 'e2', 'AssociationId': 'a'}]}),
        ('describe_network_interfaces', {'NextToken': 'n', 'NetworkInterfaces': [
            {'NetworkInterfaceId': 'eni-1', 'Description': 'nat', 'PrivateIpAddresses': [
                {'PrivateIpAddress': '10.0.0.1', 'Association': {'PublicIp': '54.0.0.2'}}]}]}),
        ('describe_network_interfaces', {'NetworkInterfaces': [
            {'NetworkInterfaceId': 'eni-2', 'Ipv6Addresses': [{'Ipv6Address': '2600::1'}]}]}),
        ('describe_instances', {'NextToken': 'n', 'Reservations': [
            {'Instances': [{'InstanceId': 'i-1'}]}]}),
        ('describe_instances', {'Reservations': [{'Instances': [
            {'InstanceId': 'i-2', 'PublicIpAddress': '54.0.0.3',
             'Tags': [{'Key': 'Name', 'Value': 'web'}]}]}]}))
    data = ADAPTERS['ec2'].scan({'ec2': client}, 'us-west-2')
    assert types(data) == {
        '54.0.0.1': 'elastic-ip (unattached)', '54.0.0.2': 'network-interface',
        '10.0.0.1': 'network-interface', '2600::1': 'network-interface', '54.0.0.3': 'instance'}
    assert data['54.0.0.3']['name'] == 'web'


def test_elbv2_includes_classic():
    lb = {'LoadBalancerArn': 'arn', 'LoadBalancerName': 'n'}
    v2 = stub('elbv2',
              ('describe_load_balancers', {'NextMarker': 'n', 'LoadBalancers': [{**lb, 'DNSName': 'A.x'}]}),
              ('describe_load_balancers', {'LoadBalancers': [{**lb, 'DNSName': 'b.x'}]}))
    v1 = stub('elb', ('describe_load_balancers', {'LoadBalancerDescriptions': [
        {'LoadBalancerName': 'c', 'DNSName': 'C.x'}]}))
    assert types(ADAPTERS['elbv2'].scan({'elbv2': v2, 'elb': v1}, 'us-west-2')) == {
        'a.x': 'loadbalancer', 'b.x': 'loadbalancer', 'c.x': 'classic-loadbalancer'}


def test_globalaccelerator():
    client = stub(
        'globalaccelerator',
        ('list_accelerators', {'NextToken': 'n', 'Accelerators': [
            {'AcceleratorArn': 'a', 'DnsName': 'A.x', 'IpSets': [{'IpAddresses': ['75.0.0.1']}]}]}),
        ('list_accelerators', {'Accelerators': [
            {'AcceleratorArn': 'b', 'DnsName': 'b.x', 'DualStackDnsName': 'b.dualstack.x'}]}),
        ('list_custom_routing_accelerators', {'Accelerators': [
            {'AcceleratorArn': 'c', 'DnsName': 'c.x'}]}))
    data = ADAPTERS['globalaccelerator'].scan({'globalaccelerator': client}, 'us-west-2')
    assert set(data) == {'a.x', '75.0.0.1', 'b.x', 'b.dualstack.x', 'c.x'}


def test_lightsail_stopped_instance_does_not_hide_others():
    client = stub(
        'lightsail',
        ('get_static_ips', {'staticIps': [{'arn': 's', 'name': 's', 'ipAddress': '3.0.0.1'}]}),
        ('get_instances', {'nextPageToken': 'n', 'instances': [{'arn': 'i', 'name': 'stopped'}]}),
        ('get_instances', {'instances': [{'arn': 'j', 'name': 'ok', 'publicIpAddress': '3.0.0.2'}]}),
        ('get_load_balancers', {'loadBalancers': [{'arn': 'l', 'name': 'l', 'dnsName': 'L.x'}]}))
    assert set(ADAPTERS['lightsail'].scan({'lightsail': client}, 'us-west-2')) == {
        '3.0.0.1', '3.0.0.2', 'l.x'}


def test_lightsail_skips_unsupported_regions():
    regions = ADAPTERS['lightsail'].scan_regions(boto3.Session(), ['us-west-1', 'us-west-2'])
    assert regions == ['us-west-2']


def test_cloudfront():
    class Client:
        """Stubber needs every required field of a distribution, so fake this one."""

        def get_paginator(self, operation):
            pages = {
                'list_distributions': [
                    {'DistributionList': {'Items': [{'Id': '1', 'ARN': 'a', 'Enabled': True,
                                                     'Comment': '', 'DomainName': 'D1.cloudfront.net',
                                                     'Aliases': {'Items': ['www.x']}}]}},
                    {'DistributionList': {'Items': [{'Id': '2', 'ARN': 'b', 'Enabled': False,
                                                     'DomainName': 'd2.cloudfront.net'}]}},
                    {'DistributionList': {'Quantity': 0}}],
                'list_connection_groups': [{'ConnectionGroups': [
                    {'Arn': 'c', 'Name': 'g', 'RoutingEndpoint': 'd3.cloudfront.net',
                     'CreatedTime': datetime(2026, 1, 1)}]}]}[operation]
            return type('Paginator', (), {'paginate': lambda self: iter(pages)})()

    data = ADAPTERS['cloudfront'].scan({'cloudfront': Client()}, 'us-east-1')
    assert types(data) == {'d1.cloudfront.net': 'cloudfront',
                           'd2.cloudfront.net': 'cloudfront (disabled)',
                           'd3.cloudfront.net': 'cloudfront-connection-group'}
    assert data['d1.cloudfront.net']['name'] == 'www.x'


def test_aws_errors_propagate():
    client = boto3.client('ec2', region_name='us-west-2', aws_access_key_id='x',
                          aws_secret_access_key='x')
    stubber = Stubber(client)
    stubber.add_client_error('describe_addresses', 'ExpiredToken')
    with stubber, pytest.raises(ClientError):
        ADAPTERS['ec2'].scan({'ec2': client}, 'us-west-2')
