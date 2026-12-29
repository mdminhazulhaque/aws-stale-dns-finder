from .base_adapter import BaseAdapter


class LightsailAdapter(BaseAdapter):
    """Lightsail static IPs, instances and load balancers."""

    name = 'lightsail'
    services = ('lightsail',)
    kinds = frozenset({'ip', 'loadbalancer'})

    def scan_regions(self, session, regions):
        partition = session.get_partition_for_region(regions[0])
        available = session.get_available_regions('lightsail', partition_name=partition)
        return [r for r in regions if r in available]

    def scan(self, clients, region):
        client = clients['lightsail']
        data = {}
        for static in self.paginate(client, 'get_static_ips', 'staticIps'):
            data[static['ipAddress']] = self.resource(
                'lightsail-static-ip', static['arn'], static['name'], region)
        for instance in self.paginate(client, 'get_instances', 'instances'):
            resource = self.resource('lightsail', instance['arn'], instance['name'], region)
            # Stopped instances have no public IP.
            for ip in [instance.get('publicIpAddress'), *instance.get('ipv6Addresses', [])]:
                if ip:
                    data[ip] = resource
        for lb in self.paginate(client, 'get_load_balancers', 'loadBalancers'):
            if lb.get('dnsName'):
                data[lb['dnsName'].lower()] = self.resource(
                    'lightsail-loadbalancer', lb['arn'], lb['name'], region)
        return data
