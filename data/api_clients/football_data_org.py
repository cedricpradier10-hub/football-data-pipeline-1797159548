"""
Football-Data.org Client
https://api.football-data.org/v4
Official UEFA and domestic league data.
"""

import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from .base_provider import BaseProvider, ProviderConfig, ProviderType, ProviderResponse, ProviderStatus


class FootballDataOrgClient(BaseProvider):
    """Client for Football-Data.org API v4."""

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self.logger = logging.getLogger("provider.football_data_org")

    def _make_request(self, endpoint: str, params: Optional[Dict] = None) -> ProviderResponse:
        full_params = {}
        if params:
            full_params.update(params)

        url = f"{self.config.base_url.rstrip('/')}/{endpoint.lstrip('/')}"

        start_time = time.time()
        try:
            self._rate_limit()
            response = self._session.get(url, params=full_params, timeout=self.config.timeout)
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
        """Get fixtures (matches)."""
        endpoint = "matches"
        params = {
            "status": "SCHEDULED",
        }
        if date_from:
            params["dateFrom"] = date_from
        if date_to:
            params["dateTo"] = date_to
        if league_ids:
            # Convert league IDs to competition codes
            params["competition"] = ",".join(str(l) for l in league_ids[:5])

        response = self._make_request(endpoint, params)
        if response.success:
            return response.data.get("matches", [])
        return []

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[int] = None,
        markets: Optional[List[str]] = None
    ) -> List[Dict]:
        """Football-Data.org doesn't provide odds - return empty."""
        return []

    def get_standings(
        self,
        league_id: int,
        season_id: Optional[int] = None
    ) -> List[Dict]:
        """Get standings."""
        endpoint = "competitions"
        params = {
            "standings": "true",
            "season": season_id or 2024,
        }
        if league_id:
            params["area"] = str(league_id)

        response = self._make_request(endpoint, params)
        if response.success:
            competitions = response.data.get("competitions", [])
            all_standings = []
            for comp in competitions:
                standings = comp.get("standings", [])
                if standings:
                    all_standings.extend(standings[0].get("table", []))
            return all_standings
        return []

    def get_h2h(self, team_id_1: int, team_id_2: int) -> List[Dict]:
        """Football-Data.org doesn't provide H2H - return empty."""
        return []

    def get_livescores(self) -> List[Dict]:
        """Football-Data.org doesn't provide live scores - return empty."""
        return []

    def health_check(self) -> bool:
        response = self._make_request("competitions", {"plan": "TIER_LIST"})
        return response.success