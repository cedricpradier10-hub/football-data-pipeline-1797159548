"""
TheOddsAPI Client
https://api.the-odds-api.com/v4
Real-time odds from 50+ bookmakers worldwide.
"""

import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from .base_provider import BaseProvider, ProviderConfig, ProviderType, ProviderResponse, ProviderStatus


ODDS_API_SPORTS = {
    "soccer_epl": "Premier League",
    "soccer_efl_champ": "Championship",
    "soccer_spain_la_liga": "La Liga",
    "soccer_germany_bundesliga": "Bundesliga",
    "soccer_italy_serie_a": "Serie A",
    "soccer_france_ligue_one": "Ligue 1",
    "soccer_netherlands_eredivisie": "Eredivisie",
    "soccer_portugal_primeira_liga": "Primeira Liga",
    "soccer_belgium_first_div": "Belgian Pro League",
    "soccer_brazil_campeonato": "Brasileirao",
    "soccer_usa_mls": "MLS",
    "soccer_argentina_primera": "Argentina Primera",
    "soccer_uefa_champs_league": "Champions League",
    "soccer_uefa_europa_league": "Europa League",
    "soccer_uefa_europa_conference_league": "Europa Conference League",
}


class TheOddsAPIClient(BaseProvider):
    """Client for TheOddsAPI v4."""

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self.logger = logging.getLogger("provider.the_odds_api")

    def _make_request(self, endpoint: str, params: Optional[Dict] = None) -> ProviderResponse:
        full_params = {"apiKey": self.config.api_key}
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
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        if not league_ids:
            league_ids = list(ODDS_API_SPORTS.keys())

        all_events = []
        for sport_key in league_ids:
            endpoint = f"sports/{sport_key}/events"
            params = {"dateFormat": "iso"}
            if date_from:
                params["commenceTimeFrom"] = f"{date_from}T00:00:00Z"
            if date_to:
                params["commenceTimeTo"] = f"{date_to}T23:59:59Z"

            response = self._make_request(endpoint, params)
            if response.success:
                events = response.data
                for event in events:
                    event["sport_key"] = sport_key
                    event["sport_title"] = ODDS_API_SPORTS.get(sport_key, sport_key)
                all_events.extend(events)

        return all_events

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None,
        markets: Optional[List[str]] = None,
        bookmakers: Optional[List[str]] = None
    ) -> List[Dict]:
        if markets is None:
            markets = ["h2h", "totals", "btts"]
        markets_str = ",".join(markets)

        if league_id:
            endpoint = f"sports/{league_id}/odds"
            params = {"markets": markets_str, "dateFormat": "iso"}
            if bookmakers:
                params["bookmakers"] = ",".join(bookmakers)
            if fixture_id:
                params["eventIds"] = fixture_id

            response = self._make_request(endpoint, params)
            if response.success:
                return response.data

        return []

    def get_odds_for_event(self, event_id: str, markets: Optional[List[str]] = None) -> List[Dict]:
        if markets is None:
            markets = ["h2h", "totals", "btts"]
        endpoint = f"events/{event_id}/odds"
        params = {"markets": ",".join(markets)}
        response = self._make_request(endpoint, params)
        if response.success:
            return response.data
        return []

    def get_standings(self, league_id: str, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_h2h(self, team_id_1: int, team_id_2: int) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        return []

    def health_check(self) -> bool:
        response = self._make_request("sports")
        return response.success

    def get_sports(self) -> List[Dict]:
        response = self._make_request("sports")
        if response.success:
            return response.data
        return []
