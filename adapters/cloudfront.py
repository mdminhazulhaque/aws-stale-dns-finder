from .base_adapter import BaseAdapter


class CloudFrontAdapter(BaseAdapter):
    """CloudFront distributions and the connection groups of multi-tenant ones."""

    name = 'cloudfront'
    services = ('cloudfront',)
    kinds = frozenset({'cloudfront'})
    global_region = 'us-east-1'

    def scan(self, clients, region):
        client = clients['cloudfront']
        data = {}
        for page in client.get_paginator('list_distributions').paginate():
            for dist in page['DistributionList'].get('Items', []):
                aliases = dist.get('Aliases', {}).get('Items', [])
                data[dist['DomainName'].lower()] = self.resource(
                    'cloudfront' if dist['Enabled'] else 'cloudfront (disabled)',
                    dist['ARN'], dist.get('Comment') or (aliases[0] if aliases else dist['Id']),
                    'global')
        for group in self.paginate(client, 'list_connection_groups', 'ConnectionGroups'):
            data[group['RoutingEndpoint'].lower()] = self.resource(
                'cloudfront-connection-group', group['Arn'], group['Name'], 'global')
        return data
