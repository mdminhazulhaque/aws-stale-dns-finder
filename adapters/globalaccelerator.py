from .base_adapter import BaseAdapter


class GlobalAcceleratorAdapter(BaseAdapter):
    """Standard and custom routing accelerators, by hostname and static IP."""

    name = 'globalaccelerator'
    services = ('globalaccelerator',)
    kinds = frozenset({'globalaccelerator', 'ip'})
    global_region = 'us-west-2'  # the API is only served from here

    def scan(self, clients, region):
        client = clients['globalaccelerator']
        data = {}
        for operation in ('list_accelerators', 'list_custom_routing_accelerators'):
            for accelerator in self.paginate(client, operation, 'Accelerators'):
                resource = self.resource('globalaccelerator', accelerator['AcceleratorArn'],
                                         accelerator.get('Name'), 'global')
                for key in ('DnsName', 'DualStackDnsName'):
                    if accelerator.get(key):
                        data[accelerator[key].lower()] = resource
                for ip_set in accelerator.get('IpSets', []):
                    for ip in ip_set.get('IpAddresses', []):
                        data[ip.lower()] = resource
        return data
