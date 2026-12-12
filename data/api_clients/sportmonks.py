"""
Sportmonks API Client v3
REST API for fixtures, standings, stats, odds, H2H, etc.
"""

import json
import logging
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from .base_provider import BaseProvider, ProviderConfig, ProviderType, ProviderResponse, ProviderStatus


# Sportmonks subscription league IDs (5 leagues)
SPORTMONKS_LEAGUES = {
    "bundesliga": 82,
    "ligue_1": 301,
    "la_liga": 564,
    "serie_a": 384,
    "premier_league": 462,
    "championship": 488,
    "eredivisie": 203,
    "primeira_liga": 462,
}

# Current round IDs for 2026-27 season (validated)
SPORTMONKS_CURRENT_ROUNDS = {
    82: 407264,   # Bundesliga
    301: 407263,  # Ligue 1
    564: 407265,  # La Liga
    384: 407266,  # Serie A
    462: 407267,  # Premier League
}

SEASON_START_DATES = {
    82: "2026-08-23",
    301: "2026-08-16",
    564: "2026-08-16",
    384: "2026-08-23",
    462: "2026-08-16",
}


class SportmonksClient(BaseProvider):
    """Client for Sportmonks API v3 - 5 league subscription."""

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        # Override session params for API key
        self._session.params = {"api_token": config.api_key}
        self.logger = logging.getLogger("provider.sportmonks")

    def _make_sportmonks_request(self, endpoint: str, params: Optional[Dict] = None) -> ProviderResponse:
        """Make request with Sportmonks-specific params."""
        full_params = {"api_token": self.config.api_key}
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
        """Get fixtures for date range."""
        if date_from and not date_to:
            endpoint = f"fixtures/date/{date_from}"
        elif date_from and date_to:
            endpoint = f"fixtures/between/{date_from}/{date_to}"
        else:
            endpoint = "fixtures"

        params = {
            "include": "participants,venue,scores,league,season,stage"
        }
        if league_ids:
            params["filter[leagues]"] = ",".join(str(l) for l in league_ids)

        response = self._make_sportmonks_request(endpoint, params)
        if response.success:
            return response.data.get("data", [])
        return []

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[int] = None
    ) -> List[Dict]:
        """Get odds for fixture or league."""
        if fixture_id:
            endpoint = f"fixtures/{fixture_id}/odds"
            response = self._make_sportmonks_request(endpoint)
            if response.success:
                return response.data.get("data", [])

        # Fallback: get odds via rounds (works on Trialing plan)
        if league_id:
            round_id = SPORTMONKS_CURRENT_ROUNDS.get(league_id)
            if round_id:
                includes = "fixtures.odds.market;fixtures.odds.bookmaker;fixtures.participants"
                endpoint = f"rounds/{round_id}"
                params = {"include": includes, "filters": "markets:1;bookmakers:2"}
                response = self._make_sportmonks_request(endpoint, params)
                if response.success:
                    fixtures = response.data.get("data", {}).get("fixtures", [])
                    all_odds = []
                    for fixture in fixtures:
                        for odd in fixture.get("odds", []):
                            odd["fixture_id"] = fixture.get("id")
                            all_odds.append(odd)
                    return all_odds
        return []

    def get_odds_pre_match(
        self,
        date: Optional[str] = None,
        league_id: Optional[int] = None
    ) -> List[Dict]:
        """Get pre-match odds (discovered working endpoint)."""
        if date is None:
            date = date.today().strftime("%Y-%m-%d")

        endpoint = "odds/pre-match"
        params = {"date": date, "include": "market;bookmaker;fixture"}
        if league_id:
            params["league_id"] = league_id

        response = self._make_sportmonks_request(endpoint, params)
        if response.success:
            return response.data.get("data", [])
        return []

    def get_standings(
        self,
        league_id: int,
        season_id: Optional[int] = None
    ) -> List[Dict]:
        """Get league standings."""
        endpoint = f"leagues/{league_id}/seasons/{season_id or ''}/standings"
        response = self._make_sportmonks_request(endpoint)
        if response.success:
            standings_data = response.data.get("data", [])
            if standings_data and isinstance(standings_data, list):
                return standings_data[0].get("standings", [])
        return []

    def get_team_stats(
        self,
        team_id: int,
        season_id: Optional[int] = None
    ) -> Dict:
        """Get team statistics."""
        endpoint = f"teams/{team_id}/stats"
        params = {}
        if season_id:
            params["season_id"] = season_id
        response = self._make_sportmonks_request(endpoint, params)
        if response.success:
            return response.data.get("data", {})
        return {}

    def get_h2h(self, team_id_1: int, team_id_2: int) -> List[Dict]:
        """Get head-to-head matches."""
        endpoint = f"teams/{team_id_1}/versus/{team_id_2}"
        params = {"include": "participants,venue,scores,league,season,stage"}
        response = self._make_sportmonks_request(endpoint, params)
        if response.success:
            return response.data.get("data", [])
        return []

    def get_livescores(self) -> List[Dict]:
        """Get live scores."""
        endpoint = "livescores"
        params = {"include": "participants,venue,scores,league,season,stage"}
        response = self._make_sportmonks_request(endpoint, params)
        if response.success:
            return response.data.get("data", [])
        return []

    def get_leagues(self) -> List[Dict]:
        """Get available leagues."""
        response = self._make_sportmonks_request("leagues")
        if response.success:
            return response.data.get("data", [])
        return []

    def get_seasons(self, league_id: int) -> List[Dict]:
        """Get seasons for a league."""
        endpoint = f"leagues/{league_id}/seasons"
        response = self._make_sportmonks_request(endpoint)
        if response.success:
            return response.data.get("data", [])
        return []

    def get_current_season(self, league_id: int) -> Optional[Dict]:
        """Get current season for a league."""
        seasons = self.get_seasons(league_id)
        for season in seasons:
            if season.get("is_current"):
                return season
        return seasons[0] if seasons else None

    def find_team_id(self, team_name: str, league_id: Optional[int] = None) -> Optional[int]:
        """Find team ID by name."""
        endpoint = "teams/search"
        params = {"name": team_name}
        if league_id:
            params["filter[leagues]"] = league_id

        response = self._make_sportmonks_request(endpoint, params)
        if response.success:
            teams = response.data.get("data", [])
            if teams:
                return teams[0].get("id")
        return None

    def get_fixtures_by_league_season(self, league_id: int, season_id: int) -> List[Dict]:
        """Get all fixtures for a league season."""
        endpoint = f"leagues/{league_id}/seasons/{season_id}/fixtures"
        params = {"include": "participants,venue,scores,stage"}
        response = self._make_sportmonks_request(endpoint, params)
        if response.success:
            return response.data.get("data", [])
        return []

    def health_check(self) -> bool:
        """Check API health with a simple request."""
        response = self._make_sportmonks_request("leagues", {"filter[countries]": "England"})
        return response.success