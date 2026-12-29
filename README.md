# AWS Stale DNS Finder

![AWS Stale DNS Finder](.media/aws-stale-dns-finder.drawio.png)

## Overview

AWS Stale DNS Finder is a comprehensive tool that identifies orphaned and stale DNS records across your AWS infrastructure. It cross-references Route 53 DNS records with actual AWS resources (EC2, load balancers, Global Accelerator, CloudFront and Lightsail) to find DNS entries pointing to non-existent or terminated resources.

**Key Benefits:**
- 🧹 **Clean DNS hygiene** - Find dangling DNS records (the tool only reports, it never deletes)
- 💰 **Cost optimization** - Identify unused resources that may incur costs  
- 🔍 **Security improvement** - Prevent subdomain takeover vulnerabilities
- 📊 **Infrastructure audit** - Get comprehensive visibility into your DNS-to-resource mapping

## How It Works

1. **Import DNS Records** - Extracts the A, AAAA and CNAME records from your specified Route 53 hosted zone
2. **Fetch AWS Resources** - Scans multiple AWS services across regions and accounts to inventory active resources
3. **Cross-Reference & Report** - Matches DNS records against actual resources to identify orphaned entries
4. **Generate Report** - Produces a detailed report showing stale DNS records with resource details

## Supported AWS Services

Every adapter runs on every scan.

| Adapter | Finds |
|---------|-------|
| `ec2` | Instances, Elastic IPs and network interfaces (NAT gateways, Fargate, ...) |
| `elbv2` | Application, Network and Classic load balancers |
| `globalaccelerator` | Standard and custom routing accelerators |
| `cloudfront` | Distributions and connection groups |
| `lightsail` | Instances, static IPs and load balancers |

## Report Statuses

| Status | Meaning |
|--------|---------|
| ✅ `LIVE` | The target exists in a scanned account |
| ❌ `STALE` | The target's type was scanned successfully, but the target wasn't found |
| ❔ `UNKNOWN` | Not checked: unsupported target (S3, API Gateway, external host, ...), unscanned region, or failed scan |

**Check a ❌ record before deleting it.** It is also reported when the target is in an account or
region you didn't list, when an IP is outside AWS, or when a hostname is managed by AWS on your
behalf (for example the CloudFront hostname of an API Gateway or Cognito custom domain, or of a
Lightsail distribution).

## Demo Run

```
$ python3 app.py scan-dns
🔍 Scanning DNS records from ZOONNEEDDEEAADDBBEEFF
⏩ Skipped 4 records (not A, AAAA, CNAME)
⏩ Skipped 2 records (verification record)
✅ Found 10 records, saved 4, skipped 6

$ python3 app.py scan-resources
🔍 Scanning AWS resources from org-dev, org-prod
⏩ Skipped lightsail in us-west-1 (not available there)
📦 Found 9 endpoints with ec2
📦 Found 2 endpoints with elbv2
📦 Found 0 endpoints with globalaccelerator
📦 Found 1 endpoints with cloudfront
📦 Found 0 endpoints with lightsail
✅ Found 12 endpoints, saved 12, skipped 0 duplicates

$ python3 app.py report
Record              DNS    Status    Type          Region     Name    Target
------------------  -----  --------  ------------  ---------  ------  -----------------------------------
example.com         A      ✅        loadbalancer  us-west-2  prod    prod-1.us-west-2.elb.amazonaws.com
api.example.com     A      ✅        instance      us-east-1  api     100.1.2.3
chroma.example.com  A      ❌        ip                               54.3.2.1
docs.example.com    CNAME  ❔        external                         cname.vercel-dns.com

2 live, 1 stale, 1 unknown (DNS scanned 2026-01-01T00:00:00+00:00, resources 2026-01-01T00:01:00+00:00)
```

## Command Flow

Follow this command sequence for optimal results:

| Command | Description |
|---------|-------------|
| `python3 app.py scan-dns` | 📥 Scan Route 53 DNS records |
| `python3 app.py scan-resources` | 🔍 Scan AWS resources across accounts/regions |
| `python3 app.py report` | 📊 Generate stale DNS report |
| `python3 app.py clear-data` | 🗑️ Delete this config's cached scans (optional) |

### Report Options

| Option | Description |
|--------|-------------|
| `-o table\|json\|csv` | Output format. `json` and `csv` also include the reason for each status |
| `--stale-only` | Only show stale records |
| `--exit-code` | Exit with 2 if any record is stale, or 3 if a scan had failed |

`scan-resources` exits with 1 if any scan failed, but still saves what it found.

## Configuration

### Filtering Options

You usually don't need any filters. DKIM, ACM validation and other verification records (names with a
label starting with `_`) are skipped automatically, unless they point to something the tool can
check. Records for external services show as ❔, not ❌.

To leave out more records, add regexes to `[hostedzone]`:

```ini
[hostedzone]
# Skip records whose name matches
ignore_key = ^legacy\.

# Skip records whose value matches
ignore_value = \.example\.net\.?$
```

Keep them specific. A broad word like `vpn` also hides a stale `vpn.example.com`.

### Multiple Configs

`config.ini` is used by default. Use `--config` (before the command) for others:

```bash
python3 app.py --config config.example.com.ini scan-dns
python3 app.py --config config.example.com.ini scan-resources
python3 app.py --config config.example.com.ini report
```

`config.ini` and `config.*.ini` are gitignored, except `config.example.ini`. Each config has its own
cache files, saved next to it.

### Multi-Account Setup

Configure multiple AWS profiles for cross-account scanning:

```ini
[search-profiles]
prod-account
dev-account
staging-account
security-account
```

### Custom Regions

Specify which AWS regions to scan:

```ini
[search-regions]
us-east-1
us-west-2
eu-west-1
ap-southeast-1
```

## Quick Start

### Prerequisites

- **AWS CLI** configured with appropriate permissions
- **Python 3.10+** installed
- **AWS profiles** set up for target accounts
- **Route 53 access** to the hosted zone you want to audit

### IAM Permissions

All calls are read-only. The hosted zone profile needs `route53:ListResourceRecordSets`. Each
profile in `[search-profiles]` needs all of these. A missing one shows up as a failed scan:

```
ec2:DescribeAddresses
ec2:DescribeInstances
ec2:DescribeNetworkInterfaces
elasticloadbalancing:DescribeLoadBalancers
globalaccelerator:ListAccelerators
globalaccelerator:ListCustomRoutingAccelerators
cloudfront:ListDistributions
cloudfront:ListConnectionGroups
lightsail:GetInstances
lightsail:GetLoadBalancers
lightsail:GetStaticIps
```

### Installation

```bash
# Clone the repository
git clone https://github.com/mdminhazulhaque/aws-stale-dns-finder.git
cd aws-stale-dns-finder

# Install dependencies
pip3 install -r requirements.txt

# Create configuration file
cp config.example.ini config.ini
```

### Configuration

Edit `config.ini` to match your environment:

```ini
[hostedzone]
hostedzoneid = /hostedzone/YOUR_ZONE_ID_HERE
profile = your-route53-profile

[search-profiles]
account-dev
account-prod
account-staging

[search-regions]
us-east-1
us-west-2
eu-west-1
```

### Usage

Run these commands in sequence:

```bash
# 1. Scan DNS records from Route 53
python3 app.py scan-dns

# 2. Scan AWS resources across accounts/regions
python3 app.py scan-resources

# 3. Generate stale DNS report
python3 app.py report

# Optional: Clear cached data for fresh run
python3 app.py clear-data
```

## Development

```bash
pip3 install -r requirements-dev.txt
python3 -m pytest
```

To support another service, add an adapter in `adapters/` and register it in `adapters/__init__.py`.
If it introduces a new kind of target, add that to `lib/targets.py` too.

## Roadmap

- [ ] **Elastic Beanstalk support** - Include EB environment endpoints

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
