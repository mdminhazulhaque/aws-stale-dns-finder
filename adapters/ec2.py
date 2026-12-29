from .base_adapter import BaseAdapter


class EC2Adapter(BaseAdapter):
    """Elastic IPs, network interfaces (NAT, Fargate, NLB, ...) and instances."""

    name = 'ec2'
    services = ('ec2',)
    kinds = frozenset({'ip'})

    def scan(self, clients, region):
        ec2 = clients['ec2']
        data = {}

        # Least to most specific: later entries replace earlier ones for the same IP.
        for address in ec2.describe_addresses()['Addresses']:
            if 'PublicIp' in address:
                type_ = 'elastic-ip' if 'AssociationId' in address else 'elastic-ip (unattached)'
                data[address['PublicIp']] = self.resource(
                    type_, address.get('AllocationId', address['PublicIp']),
                    self.find_name_tag(address.get('Tags')), region)

        for eni in self.paginate(ec2, 'describe_network_interfaces', 'NetworkInterfaces'):
            resource = self.resource(
                'network-interface', eni['NetworkInterfaceId'],
                self.find_name_tag(eni.get('TagSet')) or eni.get('Description'), region)
            for private in eni.get('PrivateIpAddresses', []):
                for ip in (private.get('PrivateIpAddress'),
                           private.get('Association', {}).get('PublicIp')):
                    if ip:
                        data[ip] = resource
            for ipv6 in eni.get('Ipv6Addresses', []):
                data[ipv6['Ipv6Address']] = resource

        for reservation in self.paginate(ec2, 'describe_instances', 'Reservations'):
            for instance in reservation['Instances']:
                resource = self.resource('instance', instance['InstanceId'],
                                         self.find_name_tag(instance.get('Tags')), region)
                for key in ('PublicIpAddress', 'PrivateIpAddress', 'Ipv6Address'):
                    if instance.get(key):
                        data[instance[key]] = resource

        return data
