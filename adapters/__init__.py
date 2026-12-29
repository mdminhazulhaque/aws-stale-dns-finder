"""AWS service adapters. Add new ones to ADAPTERS to make them configurable."""

from .base_adapter import BaseAdapter
from .cloudfront import CloudFrontAdapter
from .ec2 import EC2Adapter
from .elbv2 import ELBv2Adapter
from .globalaccelerator import GlobalAcceleratorAdapter
from .lightsail import LightsailAdapter

ADAPTERS = {adapter.name: adapter for adapter in (
    EC2Adapter(),
    ELBv2Adapter(),
    GlobalAcceleratorAdapter(),
    CloudFrontAdapter(),
    LightsailAdapter(),
)}

__all__ = ['ADAPTERS', 'BaseAdapter']
