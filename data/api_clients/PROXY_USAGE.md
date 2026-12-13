# Proxy Configuration Guide for Cloudflare Bypass

## Overview

The football-data-pipeline now supports proxy configuration to bypass Cloudflare protection on sites like OddsPortal and OddsChecker.

## Quick Start

### 1. Environment Variables (Recommended)

```bash
# Single proxy
export PROXY_URL="http://user:pass@proxy.example.com:8080"

# Multiple proxies (comma-separated)
export PROXIES="http://user1:pass1@proxy1.com:8080,http://user2:pass2@proxy2.com:8080"

# Or use a proxy file
export PROXY_FILE="/path/to/proxies.txt"
```

### 2. Python Configuration

```python
from data.api_clients.unified_client import create_unified_client

# Using proxy file
client = create_unified_client(
    proxy_config={
        'proxy_file': '/path/to/proxies.txt'
    }
)

# Using environment variables
import os
os.environ['PROXY_URL'] = 'http://user:pass@proxy.example.com:8080'
os.environ['PROXIES'] = 'http://p1:8080,http://p2:8080'

client = create_unified_client(
    proxy_config={'env': True}
)
```

### 3. Per-Scraper Configuration

```python
from data.api_clients.aggregators import OddsPortalScraper, PROXY_MANAGER
from data.api_clients.base_provider import ProviderConfig, ProviderType

config = ProviderConfig(
    name="oddsportal",
    provider_type=ProviderType.WEB_SCRAPER,
    base_url="https://www.oddsportal.com",
    rate_limit=1.0
)

scraper = OddsPortalScraper(config)

# Configure proxies for this scraper
scraper.configure_proxies(
    proxies=[
        "http://user1:pass1@proxy1.com:8080",
        "http://user2:pass2@proxy2.com:8080"
    ],
    proxy_file="/path/to/proxies.txt"
)

# Or use the proxy manager directly
PROXY_MANAGER.add_proxy("http://user:pass@host:port")
```

## Proxy File Format

Create a text file with one proxy per line:

```text
# proxies.txt
# Format: http://username:password@host:port
# Lines starting with # are comments

http://user1:pass1@proxy1.example.com:8080
http://user2:pass2@proxy2.example.com:8080
http://user3:pass3@proxy3.example.com:8080
```

## Proxy Requirements

| Requirement | Details |
|-------------|---------|
| **Type** | HTTP/HTTPS proxies (SOCKS5 also works with undetected-chromedriver) |
| **Authentication** | Username/password supported in URL format |
| **Protocol** | HTTP (most common) |
| **Speed** | < 5s latency recommended |
| **Location** | Match target site's region (e.g., UK/EU for OddsPortal/OddsChecker) |

## Recommended Proxy Services

| Service | Type | Best For |
|---------|------|----------|
| **Smartproxy** | Residential | High success rate, global coverage |
| **BrightData** | Residential/DC | Enterprise, large scale |
| **Oxylabs** | Residential | Premium quality |
| **ScraperAPI** | Managed | Hands-off, handles Cloudflare |
| **Webshare** | Residential | Cost-effective |

## Free Proxy Lists (For Testing Only)

- https://github.com/proxifly/free-proxy-list
- https://github.com/TheSpeedX/SOCKS-List
- https://free-proxy-list.net/

⚠️ **Warning**: Free proxies are unreliable, slow, and often blocked by Cloudflare.

## Troubleshooting

### Cloudflare Still Blocking?

1. **Use residential proxies** - Datacenter IPs are easily detected
2. **Rotate User-Agent** - The code auto-rotates, but add custom ones
3. **Increase delays** - Increase `base_delay` in `_fetch_page_with_retry`
4. **Check proxy health** - Use `PROXY_MANAGER.get_proxy()` to verify

### Proxy Not Working?

```python
# Check current proxy
from data.api_clients.aggregators import PROXY_MANAGER
print(PROXY_MANAGER.get_proxy())

# Check failed proxies
print(PROXY_MANAGER.failed_proxies)

# Mark a proxy as failed manually
PROXY_MANAGER.mark_failed("http://bad-proxy.com:8080")
```

### Testing Proxy Connection

```python
from data.api_clients.aggregators import OddsPortalScraper
from data.api_clients.base_provider import ProviderConfig, ProviderType

config = ProviderConfig(
    name="oddsportal",
    provider_type=ProviderType.WEB_SCRAPER,
    base_url="https://www.oddsportal.com",
    rate_limit=1.0
)
scraper = OddsPortalScraper(config)

# Test with configured proxies
health = scraper.health_check()
print(f"Health check: {health}")
```

## Integration with UnifiedClient

```python
from data.api_clients.unified_client import create_unified_client

# Full configuration with proxies
client = create_unified_client(
    sportmonks_key="YOUR_KEY",
    odds_api_key="YOUR_KEY",
    proxy_config={
        'proxy_file': '/path/to/proxies.txt',
        # or
        'proxies': ['http://p1:8080', 'http://p2:8080'],
        # or
        'env': True  # Use PROXY_URL, PROXIES env vars
    }
)

# Test OddsPortal with proxies
fixtures = client.get_fixtures(league_keys=['premier_league'])
```

## Monitoring & Logging

The proxy manager tracks:
- Active proxies
- Failed proxies (auto-marked on 429/403/connection errors)
- Current rotation index

```python
from data.api_clients.aggregators import PROXY_MANAGER

print("Active:", PROXY_MANAGER.proxies)
print("Failed:", PROXY_MANAGER.failed_proxies)
print("Available:", PROXY_MANAGER.has_proxies())
```