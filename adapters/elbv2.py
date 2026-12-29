from .base_adapter import BaseAdapter


class ELBv2Adapter(BaseAdapter):
    """
    Application, Network and Classic load balancers.

    Classic ones are included because their hostnames look the same as ALB hostnames.
    """

    name = 'elbv2'
    services = ('elbv2', 'elb')
    kinds = frozenset({'loadbalancer'})

    def scan(self, clients, region):
        data = {}
        for lb in self.paginate(clients['elbv2'], 'describe_load_balancers', 'LoadBalancers'):
            if lb.get('DNSName'):
                data[lb['DNSName'].lower()] = self.resource(
                    'loadbalancer', lb['LoadBalancerArn'], lb['LoadBalancerName'], region)
        for lb in self.paginate(clients['elb'], 'describe_load_balancers',
                                'LoadBalancerDescriptions'):
            if lb.get('DNSName'):
                data[lb['DNSName'].lower()] = self.resource(
                    'classic-loadbalancer', lb['LoadBalancerName'], lb['LoadBalancerName'], region)
        return data
