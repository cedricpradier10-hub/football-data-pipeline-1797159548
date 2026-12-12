"""
Aggregator API Clients
OddsPortal, OddsChecker, Smarket for comprehensive odds comparison.
"""

import json
import logging
import random
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from .base_provider import BaseProvider, ProviderConfig, ProviderType, ProviderResponse, ProviderStatus
from .scraper_base import BaseScraper


class OddsPortalScraper(BaseScraper):
    """OddsPortal.com scraper for historical odds and comparison."""

    BASE_URL = "https://www.oddsportal.com"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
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
        html = self._fetch_page(url, wait_for=".deactivate")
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


class OddsCheckerScraper(BaseScraper):
    """OddsChecker.com scraper for UK bookmaker odds."""

    BASE_URL = "https://www.oddschecker.com"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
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

        # UK football page
        url = f"{self.BASE_URL}/football/english/premier-league"
        html = self._fetch_page(url, wait_for=".event")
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

        # OddsChecker has specific URLs per match
        return []

    def get_standings(self, league_id: str, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        return []

    def health_check(self) -> bool:
        html = self._fetch_page(self.BASE_URL)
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