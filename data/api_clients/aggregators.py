"""
Aggregator API Clients
OddsPortal, OddsChecker, Smarket for comprehensive odds comparison.
Enhanced with Cloudflare bypass, header rotation, proxy support, and retry logic.
"""

import json
import logging
import random
import time
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from .base_provider import BaseProvider, ProviderConfig, ProviderType, ProviderResponse, ProviderStatus
from .scraper_base import BaseScraper

# =============================================================================
# Cloudflare Bypass Utilities
# =============================================================================

# Rotating User-Agents (Chrome 120-131 on Windows/macOS/Linux)
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 11.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
]

# Accept-Language variations
ACCEPT_LANGUAGES = [
    "en-US,en;q=0.9,fr;q=0.8",
    "en-GB,en;q=0.9,en-US;q=0.8",
    "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
    "en-US,en;q=0.9",
    "fr-FR,fr;q=0.9,en;q=0.8",
]

# Common HTTP headers that Cloudflare checks
SEC_CH_UA = [
    '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
    '"Google Chrome";v="130", "Chromium";v="130", "Not_A Brand";v="24"',
    '"Google Chrome";v="129", "Chromium";v="129", "Not_A Brand";v="24"',
]


def get_random_headers() -> Dict[str, str]:
    """Generate randomized headers that mimic real browsers."""
    ua = random.choice(USER_AGENTS)
    is_mac = "Macintosh" in ua
    is_linux = "Linux" in ua
    is_win = "Windows" in ua

    sec_ch_ua = random.choice(SEC_CH_UA)
    sec_ch_ua_platform = '"Windows"' if is_win else ('"macOS"' if is_mac else '"Linux"')
    sec_ch_ua_mobile = "?0"

    return {
        "User-Agent": ua,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
        "Accept-Language": random.choice(ACCEPT_LANGUAGES),
        "Accept-Encoding": "gzip, deflate, br, zstd",
        "Cache-Control": "max-age=0",
        "sec-ch-ua": sec_ch_ua,
        "sec-ch-ua-mobile": sec_ch_ua_mobile,
        "sec-ch-ua-platform": sec_ch_ua_platform,
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
        "Connection": "keep-alive",
    }


class ProxyManager:
    """Manage proxy rotation for Cloudflare bypass."""

    def __init__(self, proxy_list: Optional[List[str]] = None):
        self.proxies = proxy_list or []
        self.current_index = 0
        self.failed_proxies = set()

    def add_proxy(self, proxy: str):
        """Add a proxy to the pool."""
        if proxy not in self.proxies:
            self.proxies.append(proxy)

    def get_proxy(self) -> Optional[Dict[str, str]]:
        """Get next working proxy."""
        if not self.proxies:
            return None

        for _ in range(len(self.proxies)):
            proxy = self.proxies[self.current_index]
            self.current_index = (self.current_index + 1) % len(self.proxies)
            if proxy not in self.failed_proxies:
                return {"http": proxy, "https": proxy}

        return None

    def mark_failed(self, proxy: str):
        """Mark proxy as failed."""
        self.failed_proxies.add(proxy)

    def has_proxies(self) -> bool:
        return len(self.proxies) > len(self.failed_proxies)


# Global proxy manager (can be configured with residential proxies)
PROXY_MANAGER = ProxyManager()


def _init_proxy_manager():
    """Initialize proxy manager from environment variables."""
    import os
    env_proxies = os.environ.get("PROXY_URL") or os.environ.get("PROXIES")
    if env_proxies:
        proxies = [p.strip() for p in env_proxies.split(",") if p.strip()]
        for p in proxies:
            PROXY_MANAGER.add_proxy(p)


# Proxy manager is initialized on-demand via configure_proxies_from_env()
# Users can call this function or set environment variables before importing
# the aggregators module, or use load_proxies_from_file() manually.


def load_proxies_from_file(filepath: str) -> int:
    """Load proxies from a text file (one per line)."""
    import os
    count = 0
    if os.path.exists(filepath):
        with open(filepath, "r") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    PROXY_MANAGER.add_proxy(line)
                    count += 1
    return count


def configure_proxies_from_env() -> int:
    """Configure proxies from environment variables.

    Supported formats:
    - PROXY_URL=http://user:pass@host:port
    - PROXIES=http://host1:port,http://host2:port
    - PROXY_FILE=/path/to/proxies.txt
    """
    import os
    count = 0

    # Single proxy
    proxy_url = os.environ.get("PROXY_URL")
    if proxy_url:
        PROXY_MANAGER.add_proxy(proxy_url.strip())
        count += 1

    # Multiple proxies (comma-separated)
    proxies = os.environ.get("PROXIES")
    if proxies:
        for p in proxies.split(","):
            p = p.strip()
            if p:
                PROXY_MANAGER.add_proxy(p)
                count += 1

    # Proxy file
    proxy_file = os.environ.get("PROXY_FILE")
    if proxy_file:
        count += load_proxies_from_file(proxy_file)

    return count


# Proxy manager is initialized on-demand via configure_proxies_from_env()
# Users can call this function or set environment variables before importing
# the aggregators module, or use load_proxies_from_file() manually.


class CloudflareBypassMixin:
    """Mixin providing Cloudflare bypass capabilities."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._request_session_id = str(uuid.uuid4())[:8]
        self._consecutive_failures = 0
        self._last_successful_headers = None

    def configure_proxies(self, proxies: Optional[List[str]] = None, proxy_file: Optional[str] = None):
        """Configure proxies for this scraper instance.

        Args:
            proxies: List of proxy URLs (http://user:pass@host:port)
            proxy_file: Path to file with proxies (one per line)
        """
        if proxies:
            for p in proxies:
                PROXY_MANAGER.add_proxy(p)
        if proxy_file:
            load_proxies_from_file(proxy_file)

        self.logger.info(f"Configured proxies for {self.config.name}: {len(PROXY_MANAGER.proxies)} total")

    def get_current_proxy(self) -> Optional[Dict[str, str]]:
        """Get current proxy from manager."""
        return PROXY_MANAGER.get_proxy()

    def _get_cloudflare_headers(self) -> Dict[str, str]:
        """Get headers optimized for Cloudflare bypass."""
        headers = get_random_headers()

        # Add session-specific headers
        headers["X-Request-ID"] = self._request_session_id
        headers["X-Forwarded-For"] = f"{random.randint(1,255)}.{random.randint(1,255)}.{random.randint(1,255)}.{random.randint(1,255)}"

        return headers

    def _fetch_page_with_retry(
        self,
        url: str,
        wait_for: Optional[str] = None,
        max_retries: int = 3,
        base_delay: float = 2.0,
    ) -> Optional[str]:
        """
        Fetch page with exponential backoff retry and Cloudflare detection.
        """
        last_exception = None

        for attempt in range(max_retries):
            try:
                # Get fresh headers for each attempt
                self._session.headers.update(self._get_cloudflare_headers())

                # Try requests first with proxy
                proxy = PROXY_MANAGER.get_proxy() if PROXY_MANAGER.has_proxies() else None

                self._rate_limit()
                response = self._session.get(
                    url,
                    timeout=self.config.timeout,
                    proxies=proxy,
                    allow_redirects=True
                )
                self._request_count += 1

                if response.status_code == 200:
                    content = response.text
                    # Check for Cloudflare challenge
                    if self._is_cloudflare_challenge(content):
                        self.logger.warning(f"Cloudflare challenge detected on {url} (attempt {attempt + 1})")
                        if proxy:
                            PROXY_MANAGER.mark_failed(f"{proxy['http']}")
                        self._consecutive_failures += 1
                        # Fall through to Selenium
                    else:
                        self._consecutive_failures = 0
                        self._last_successful_headers = dict(self._session.headers)
                        return content

                elif response.status_code == 429:
                    self._status = ProviderStatus.RATE_LIMITED
                    self.logger.warning(f"Rate limited (429) on {url}")
                    delay = base_delay * (2 ** attempt) + random.uniform(0, 1)
                    time.sleep(delay)
                    continue

                elif response.status_code in (401, 403):
                    self._status = ProviderStatus.AUTH_ERROR
                    self.logger.warning(f"Auth error ({response.status_code}) on {url}")
                    break

            except requests.exceptions.ProxyError as e:
                self.logger.warning(f"Proxy error: {e}")
                if proxy:
                    PROXY_MANAGER.mark_failed(f"{proxy['http']}")
            except requests.exceptions.RequestException as e:
                last_exception = e
                self.logger.debug(f"Requests failed for {url}: {e}")

            # Exponential backoff with jitter
            if attempt < max_retries - 1:
                delay = base_delay * (2 ** attempt) + random.uniform(0, 1.5)
                self.logger.debug(f"Retrying in {delay:.1f}s (attempt {attempt + 2}/{max_retries})")
                time.sleep(delay)

        # Fallback to Selenium if requests failed
        if self._use_selenium:
            self.logger.info(f"Falling back to Selenium for {url}")
            return self._fetch_with_selenium(url, wait_for)

        if last_exception:
            self.logger.error(f"All retries failed for {url}: {last_exception}")

        return None

    def _is_cloudflare_challenge(self, content: str) -> bool:
        """Detect Cloudflare challenge pages.

        More accurate detection - only flag as challenge if:
        1. Page is minimal (challenge pages are typically small)
        2. Contains explicit challenge indicators
        3. Does NOT contain expected content selectors
        """
        content_lower = content.lower()

        # If page is substantial (> 50KB), it's likely loaded content, not a challenge
        if len(content) > 50000:
            return False

        # Explicit challenge page indicators (more specific)
        strong_indicators = [
            "cf-browser-verification",
            "cf-challenge-running",
            "challenge-platform",
            "turnstile",
            "just a moment",
            "checking your browser before accessing",
            "ddos protection by cloudflare",
        ]

        # Weak indicators that might appear in normal pages
        weak_indicators = [
            "challenge",
            "ray id",
            "cf-ray",
            "cloudflare",
        ]

        # Check strong indicators first
        for indicator in strong_indicators:
            if indicator in content_lower:
                return True

        # For weak indicators, only flag if page is very small (likely challenge page)
        if len(content) < 10000:
            for indicator in weak_indicators:
                if indicator in content_lower:
                    return True

        return False

    def _fetch_with_selenium(self, url: str, wait_for: Optional[str] = None) -> Optional[str]:
        """Fetch using Selenium with enhanced anti-detection."""
        driver = self._get_selenium_driver()
        if not driver:
            return None

        try:
            # Set custom headers via CDP if available
            try:
                driver.execute_cdp_cmd("Network.setExtraHTTPHeaders", {
                    "headers": self._get_cloudflare_headers()
                })
            except Exception:
                pass  # CDP not available

            driver.get(url)

            if wait_for:
                from selenium.webdriver.support.ui import WebDriverWait
                from selenium.webdriver.support import expected_conditions as EC
                from selenium.webdriver.common.by import By
                try:
                    WebDriverWait(driver, 15).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, wait_for))
                    )
                except Exception as e:
                    self.logger.warning(f"Wait for '{wait_for}' timed out: {e}")

            # Additional wait for dynamic content
            time.sleep(random.uniform(3, 6))

            # Check for Cloudflare in Selenium
            page_source = driver.page_source
            if self._is_cloudflare_challenge(page_source):
                self.logger.error(f"Cloudflare challenge detected in Selenium for {url}")
                # Try to wait for challenge to complete
                time.sleep(10)
                page_source = driver.page_source
                if self._is_cloudflare_challenge(page_source):
                    return None

            return page_source

        except Exception as e:
            self.logger.error(f"Selenium error for {url}: {e}")
            return None


class OddsPortalScraper(CloudflareBypassMixin, BaseScraper):
    """OddsPortal.com scraper for historical odds and comparison.

    Enhanced with Cloudflare bypass, header rotation, and proxy support.
    """

    BASE_URL = "https://www.oddsportal.com"

    def __init__(self, config: ProviderConfig):
        # Initialize CloudflareMixin first, then BaseScraper
        CloudflareBypassMixin.__init__(self, config)
        BaseScraper.__init__(self, config)
        self._use_selenium = True  # OddsPortal requires JS rendering

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from OddsPortal."""
        if not date_from:
            date_from = date.today().strftime("%Y-%m-%d")

        url = f"{self.BASE_URL}/soccer/results/"
        html = self._fetch_page_with_retry(url, wait_for=".deactivate", max_retries=3)
        if not html:
            return []

        soup = self._parse_with_soup(html)
        matches = []

        for match_elem in soup.select(".deactivate"):
            try:
                home = match_elem.select_one(".name .home")
                away = match_elem.select_one(".name .away")
                score = match_elem.select_one(".score")
                time_elem = match_elem.select_one(".date")

                if not home or not away:
                    continue

                matches.append({
                    "id": f"oddsportal_{home.get_text(strip=True)}_{away.get_text(strip=True)}",
                    "home_team": home.get_text(strip=True),
                    "away_team": away.get_text(strip=True),
                    "date": date_from,
                    "time": time_elem.get_text(strip=True) if time_elem else None,
                    "status": "finished",
                    "source": "oddsportal",
                })

                if score:
                    scores = score.get_text(strip=True).split(":")
                    if len(scores) == 2:
                        matches[-1]["home_score"] = int(scores[0])
                        matches[-1]["away_score"] = int(scores[1])

            except Exception as e:
                self.logger.debug(f"OddsPortal parse error: {e}")

        return matches

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        """Get odds from OddsPortal match page."""
        if not home_team or not away_team:
            return []

        # Search for match
        search_url = f"{self.BASE_URL}/search/"
        # OddsPortal search requires JS - use Selenium
        driver = self._get_selenium_driver()
        if not driver:
            return []

        try:
            driver.get(search_url)
            time.sleep(2)

            # Find match and navigate to odds page
            # This is simplified - real implementation would need more robust search
            return []
        except Exception as e:
            self.logger.error(f"OddsPortal search error: {e}")

        return []

    def get_match_odds(self, match_url: str) -> List[Dict]:
        """Get odds for a specific match URL."""
        html = self._fetch_page(match_url, wait_for=".table-main")
        if not html:
            return []

        soup = self._parse_with_soup(html)
        odds = []

        for bookie_row in soup.select(".table-main tr"):
            try:
                bookie = bookie_row.select_one(".bookie")
                home_odd = bookie_row.select_one(".odds-nowrp:nth-of-type(1)")
                draw_odd = bookie_row.select_one(".odds-nowrp:nth-of-type(2)")
                away_odd = bookie_row.select_one(".odds-nowrp:nth-of-type(3)")

                if bookie and home_odd and draw_odd and away_odd:
                    odds.append({
                        "provider": "oddsportal",
                        "bookmaker": bookie.get_text(strip=True),
                        "home_odds": float(home_odd.get_text(strip=True)),
                        "draw_odds": float(draw_odd.get_text(strip=True)),
                        "away_odds": float(away_odd.get_text(strip=True)),
                    })
            except Exception as e:
                self.logger.debug(f"OddsPortal odds parse error: {e}")

        return odds

    def get_standings(self, league_id: str, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        return []

    def health_check(self) -> bool:
        html = self._fetch_page(self.BASE_URL)
        return html is not None


class OddsCheckerScraper(CloudflareBypassMixin, BaseScraper):
    """OddsChecker.com scraper for UK bookmaker odds.

    Enhanced with Cloudflare bypass, header rotation, proxy support, and retry logic.
    """

    BASE_URL = "https://www.oddschecker.com"

    def __init__(self, config: ProviderConfig):
        # Initialize CloudflareMixin first, then BaseScraper
        CloudflareBypassMixin.__init__(self, config)
        BaseScraper.__init__(self, config)
        self._use_selenium = True

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from OddsChecker."""
        if not date_from:
            date_from = date.today().strftime("%Y-%m-%d")

        url = f"{self.BASE_URL}/football/english/premier-league"
        html = self._fetch_page_with_retry(url, wait_for=".event", max_retries=3)
        if not html:
            return []

        soup = self._parse_with_soup(html)
        matches = []

        for match_elem in soup.select(".event, .match"):
            try:
                teams = match_elem.select_one(".team-names, .teams")
                time_elem = match_elem.select_one(".time, .kickoff")

                if not teams:
                    continue

                team_text = teams.get_text(strip=True)
                if " v " in team_text:
                    home, away = team_text.split(" v ")
                else:
                    continue

                matches.append({
                    "id": f"oddschecker_{home}_{away}",
                    "home_team": home.strip(),
                    "away_team": away.strip(),
                    "date": date_from,
                    "time": time_elem.get_text(strip=True) if time_elem else None,
                    "status": "scheduled",
                    "source": "oddschecker",
                })
            except Exception as e:
                self.logger.debug(f"OddsChecker parse error: {e}")

        return matches

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        """Get odds from OddsChecker match page."""
        if not home_team or not away_team:
            return []

        # Search for match using Selenium
        return []

    def get_standings(self, league_id: str, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        return []

    def health_check(self) -> bool:
        html = self._fetch_page_with_retry(self.BASE_URL, max_retries=2)
        return html is not None


class SmarketClient(BaseProvider):
    """Smarkets betting exchange API."""

    BASE_URL = "https://api.smarkets.com/v3"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def _make_request(self, endpoint: str, params: Optional[Dict] = None) -> ProviderResponse:
        url = f"{self.config.base_url.rstrip('/')}/{endpoint.lstrip('/')}"

        start_time = time.time()
        try:
            self._rate_limit()
            response = self._session.get(url, params=params, timeout=self.config.timeout)
            latency_ms = (time.time() - start_time) * 1000
            self._request_count += 1

            if response.status_code == 429:
                self._status = ProviderStatus.RATE_LIMITED
                return ProviderResponse(
                    provider=self.config.name,
                    success=False,
                    error="Rate limited",
                    status_code=429,
                    latency_ms=latency_ms
                )

            if response.status_code in (401, 403):
                self._status = ProviderStatus.AUTH_ERROR
                return ProviderResponse(
                    provider=self.config.name,
                    success=False,
                    error="Authentication error",
                    status_code=response.status_code,
                    latency_ms=latency_ms
                )

            response.raise_for_status()
            self._status = ProviderStatus.HEALTHY
            return ProviderResponse(
                provider=self.config.name,
                success=True,
                data=response.json(),
                status_code=response.status_code,
                latency_ms=latency_ms
            )

        except Exception as e:
            self._status = ProviderStatus.DEGRADED
            return ProviderResponse(
                provider=self.config.name,
                success=False,
                error=str(e),
                latency_ms=(time.time() - start_time) * 1000
            )

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[int]] = None
    ) -> List[Dict]:
        """Get fixtures from Smarkets."""
        endpoint = "events"
        params = {
            "sport": "football",
            "states": "open",
        }
        if date_from:
            params["starts_after"] = f"{date_from}T00:00:00Z"
        if date_to:
            params["starts_before"] = f"{date_to}T23:59:59Z"

        response = self._make_request(endpoint, params)
        if response.success:
            return response.data.get("events", [])
        return []

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[int] = None
    ) -> List[Dict]:
        """Get odds from Smarkets (back/lay prices)."""
        if not fixture_id:
            return []

        endpoint = f"events/{fixture_id}/quotes"
        response = self._make_request(endpoint)
        if response.success:
            return response.data.get("quotes", [])
        return []

    def get_standings(self, league_id: int, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        endpoint = "events"
        params = {"sport": "football", "states": "live"}
        response = self._make_request(endpoint, params)
        if response.success:
            return response.data.get("events", [])
        return []

    def health_check(self) -> bool:
        response = self._make_request("events", {"sport": "football", "limit": 1})
        return response.success


class BetfairExchangeClient(BaseProvider):
    """Betfair Exchange API - the largest betting exchange."""

    BASE_URL = "https://api.betfair.com/exchange/betting/json-rpc/v1"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self._app_key = config.api_key  # App key
        self._session_token = None

    def _make_request(self, endpoint: str, method: str, params: Optional[Dict] = None) -> ProviderResponse:
        url = f"{self.config.base_url.rstrip('/')}/{endpoint.lstrip('/')}"

        headers = {
            "X-Application": self._app_key,
            "Content-Type": "application/json",
        }
        if self._session_token:
            headers["X-Authentication"] = self._session_token

        payload = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params or {},
            "id": 1
        }

        start_time = time.time()
        try:
            self._rate_limit()
            response = self._session.post(url, json=payload, headers=headers, timeout=self.config.timeout)
            latency_ms = (time.time() - start_time) * 1000
            self._request_count += 1

            if response.status_code == 429:
                self._status = ProviderStatus.RATE_LIMITED
                return ProviderResponse(
                    provider=self.config.name,
                    success=False,
                    error="Rate limited",
                    status_code=429,
                    latency_ms=latency_ms
                )

            response.raise_for_status()
            result = response.json()
            if "error" in result:
                self._status = ProviderStatus.DEGRADED
                return ProviderResponse(
                    provider=self.config.name,
                    success=False,
                    error=result["error"].get("message", "Unknown error"),
                    status_code=response.status_code,
                    latency_ms=latency_ms
                )

            self._status = ProviderStatus.HEALTHY
            return ProviderResponse(
                provider=self.config.name,
                success=True,
                data=result.get("result", {}),
                status_code=response.status_code,
                latency_ms=latency_ms
            )

        except Exception as e:
            self._status = ProviderStatus.DEGRADED
            return ProviderResponse(
                provider=self.config.name,
                success=False,
                error=str(e),
                latency_ms=(time.time() - start_time) * 1000
            )

    def login(self, username: str, password: str) -> bool:
        """Login to Betfair and get session token."""
        endpoint = "login"
        params = {"username": username, "password": password}
        response = self._make_request(endpoint, "login", params)
        if response.success:
            self._session_token = response.data.get("token")
            return True
        return False

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[int]] = None
    ) -> List[Dict]:
        """Get fixtures from Betfair Exchange."""
        if not self._session_token:
            return []

        endpoint = "listEvents"
        params = {
            "filter": {
                "eventTypeIds": ["1"],  # Soccer
                "marketStartTime": {
                    "from": f"{date_from or date.today()}T00:00:00Z",
                    "to": f"{date_to or (date.today()).strftime('%Y-%m-%d')}T23:59:59Z"
                }
            }
        }
        if league_ids:
            params["filter"]["competitionIds"] = [str(l) for l in league_ids]

        response = self._make_request(endpoint, "listEvents", params)
        if response.success:
            return response.data
        return []

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[int] = None
    ) -> List[Dict]:
        """Get odds (back/lay) from Betfair Exchange."""
        if not fixture_id or not self._session_token:
            return []

        endpoint = "listMarketBook"
        params = {
            "marketIds": [fixture_id],
            "priceProjection": {
                "priceData": ["EX_BEST_OFFERS", "EX_ALL_OFFERS"]
            }
        }

        response = self._make_request(endpoint, "listMarketBook", params)
        if response.success:
            return response.data
        return []

    def get_standings(self, league_id: int, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        if not self._session_token:
            return []

        endpoint = "listEvents"
        params = {
            "filter": {
                "eventTypeIds": ["1"],
                "inPlayOnly": True
            }
        }

        response = self._make_request(endpoint, "listEvents", params)
        if response.success:
            return response.data
        return []

    def health_check(self) -> bool:
        return self._session_token is not None


# Import time
import time