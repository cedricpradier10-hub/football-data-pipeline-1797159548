"""
Base Provider Architecture for Football Data Sources
Supports REST APIs, Web Scrapers, and Aggregator APIs.
"""

import asyncio
import json
import logging
import time
from abc import ABC, abstractmethod
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from dataclasses import dataclass, field
from enum import Enum

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class ProviderType(Enum):
    """Type of data provider."""
    REST_API = "rest_api"          # Sportmonks, TheOddsAPI, Football-Data.org
    WEB_SCRAPER = "web_scraper"    # FlashScore, BeSoccer, Betclic
    AGGREGATOR = "aggregator"      # OddsPortal, OddsChecker
    EXCHANGE = "exchange"          # Betfair, Pinnacle
    BOOKMAKER = "bookmaker"        # Bet365, Unibet, Winamax


class ProviderStatus(Enum):
    """Provider health status."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    RATE_LIMITED = "rate_limited"
    AUTH_ERROR = "auth_error"


@dataclass
class ProviderConfig:
    """Configuration for a data provider."""
    name: str
    provider_type: ProviderType
    base_url: str
    api_key: Optional[str] = None
    rate_limit: float = 1.0          # requests per second
    timeout: int = 30
    cache_ttl_hours: int = 4
    headers: Dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    priority: int = 1                # higher = preferred
    use_selenium: bool = False       # enable Selenium for web scraping

    def __post_init__(self):
        if not self.headers:
            self.headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json",
            }


@dataclass
class ProviderResponse:
    """Standardized provider response."""
    provider: str
    success: bool
    data: Any = None
    error: Optional[str] = None
    status_code: Optional[int] = None
    latency_ms: float = 0
    timestamp: datetime = field(default_factory=datetime.now)
    cached: bool = False


class BaseProvider(ABC):
    """Abstract base class for all data providers."""

    def __init__(self, config: ProviderConfig, cache_dir: Optional[Path] = None):
        self.config = config
        self.logger = logging.getLogger(f"provider.{config.name}")
        self._cache_dir = cache_dir or Path(__file__).parent.parent / "cache" / config.name
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._session = self._create_session()
        self._status = ProviderStatus.HEALTHY
        self._last_error: Optional[str] = None
        self._request_count = 0
        self._last_request_time = 0.0

    def _create_session(self) -> requests.Session:
        """Create HTTP session with retry strategy."""
        session = requests.Session()

        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "OPTIONS"]
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        session.headers.update(self.config.headers)
        return session

    def _rate_limit(self):
        """Enforce rate limiting."""
        elapsed = time.time() - self._last_request_time
        min_interval = 1.0 / self.config.rate_limit if self.config.rate_limit > 0 else 0
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        self._last_request_time = time.time()

    def _get_cache_path(self, key: str) -> Path:
        """Get cache file path for a request key."""
        safe_key = key.replace("/", "_").replace(":", "_").replace("?", "_")
        return self._cache_dir / f"{safe_key}.json"

    def _load_cache(self, key: str) -> Optional[Any]:
        """Load cached response if valid."""
        cache_path = self._get_cache_path(key)
        if cache_path.exists():
            try:
                with open(cache_path, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                cache_time = datetime.fromisoformat(cached["timestamp"])
                if (datetime.now() - cache_time).total_seconds() < self.config.cache_ttl_hours * 3600:
                    return cached["data"]
            except Exception:
                pass
        return None

    def _save_cache(self, key: str, data: Any):
        """Save response to cache."""
        cache_path = self._get_cache_path(key)
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump({
                    "timestamp": datetime.now().isoformat(),
                    "data": data
                }, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _make_request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict] = None,
        data: Optional[Dict] = None,
        use_cache: bool = True
    ) -> ProviderResponse:
        """Make HTTP request with caching, rate limiting, and error handling."""
        if not self.config.enabled:
            return ProviderResponse(
                provider=self.config.name,
                success=False,
                error="Provider disabled"
            )

        url = f"{self.config.base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        cache_key = f"{method}:{url}:{json.dumps(params, sort_keys=True) if params else ''}"

        # Check cache first
        if use_cache and method == "GET":
            cached = self._load_cache(cache_key)
            if cached is not None:
                return ProviderResponse(
                    provider=self.config.name,
                    success=True,
                    data=cached,
                    cached=True
                )

        self._rate_limit()

        start_time = time.time()
        try:
            request_kwargs = {
                "timeout": self.config.timeout,
                "headers": self.config.headers
            }
            if params:
                request_kwargs["params"] = params
            if data:
                request_kwargs["json"] = data

            response = self._session.request(method, url, **request_kwargs)
            latency_ms = (time.time() - start_time) * 1000
            self._request_count += 1

            if response.status_code == 429:
                self._status = ProviderStatus.RATE_LIMITED
                self._last_error = "Rate limited"
                return ProviderResponse(
                    provider=self.config.name,
                    success=False,
                    error="Rate limited",
                    status_code=429,
                    latency_ms=latency_ms
                )

            if response.status_code in (401, 403):
                self._status = ProviderStatus.AUTH_ERROR
                self._last_error = "Authentication error"
                return ProviderResponse(
                    provider=self.config.name,
                    success=False,
                    error="Authentication error",
                    status_code=response.status_code,
                    latency_ms=latency_ms
                )

            response.raise_for_status()
            result = response.json()

            # Save to cache
            if use_cache and method == "GET":
                self._save_cache(cache_key, result)

            self._status = ProviderStatus.HEALTHY
            self._last_error = None

            return ProviderResponse(
                provider=self.config.name,
                success=True,
                data=result,
                status_code=response.status_code,
                latency_ms=latency_ms
            )

        except requests.exceptions.Timeout:
            self._status = ProviderStatus.DEGRADED
            self._last_error = "Timeout"
            return ProviderResponse(
                provider=self.config.name,
                success=False,
                error="Request timeout",
                latency_ms=(time.time() - start_time) * 1000
            )
        except requests.exceptions.RequestException as e:
            self._status = ProviderStatus.DEGRADED
            self._last_error = str(e)
            return ProviderResponse(
                provider=self.config.name,
                success=False,
                error=str(e),
                latency_ms=(time.time() - start_time) * 1000
            )

    # Abstract methods to implement
    @abstractmethod
    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[int]] = None
    ) -> List[Dict]:
        """Get fixtures/matches for a date range."""
        pass

    @abstractmethod
    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[int] = None
    ) -> List[Dict]:
        """Get odds for a match."""
        pass

    @abstractmethod
    def get_standings(
        self,
        league_id: int,
        season_id: Optional[int] = None
    ) -> List[Dict]:
        """Get league standings."""
        pass

    # Optional methods
    def get_team_stats(self, team_id: int, season_id: Optional[int] = None) -> Dict:
        """Get team statistics."""
        return {}

    def get_h2h(self, team_id_1: int, team_id_2: int) -> List[Dict]:
        """Get head-to-head matches."""
        return []

    def get_livescores(self) -> List[Dict]:
        """Get live scores."""
        return []

    def health_check(self) -> bool:
        """Check provider health."""
        return self._status == ProviderStatus.HEALTHY

    @property
    def status(self) -> ProviderStatus:
        return self._status

    @property
    def name(self) -> str:
        return self.config.name

    def close(self):
        """Close session and cleanup."""
        self._session.close()


# Provider Registry
class ProviderRegistry:
    """Registry for managing all data providers."""

    _providers: Dict[str, BaseProvider] = {}

    @classmethod
    def register(cls, provider: BaseProvider):
        cls._providers[provider.name] = provider

    @classmethod
    def get(cls, name: str) -> Optional[BaseProvider]:
        return cls._providers.get(name)

    @classmethod
    def get_all(cls) -> List[BaseProvider]:
        return list(cls._providers.values())

    @classmethod
    def get_by_type(cls, provider_type: ProviderType) -> List[BaseProvider]:
        return [p for p in cls._providers.values() if p.config.provider_type == provider_type]

    @classmethod
    def get_enabled(cls) -> List[BaseProvider]:
        return [p for p in cls._providers.values() if p.config.enabled]

    @classmethod
    def health_check_all(cls) -> Dict[str, bool]:
        return {name: p.health_check() for name, p in cls._providers.items()}

    @classmethod
    def close_all(cls):
        for provider in cls._providers.values():
            provider.close()
        cls._providers.clear()


# Convenience function for async usage
async def run_in_thread(func, *args, **kwargs):
    """Run synchronous function in thread pool."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, lambda: func(*args, **kwargs))