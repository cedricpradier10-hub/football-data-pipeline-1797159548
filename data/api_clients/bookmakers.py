"""
Bookmaker API Clients for French Market
Betclic, Winamax, Bet365, Unibet, etc.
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


class BetclicClient(BaseScraper):
    """Betclic.fr scraper for odds and fixtures."""

    BASE_URL = "https://www.betclic.fr"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from Betclic football page."""
        url = f"{self.BASE_URL}/paris-football"
        html = self._fetch_page(url, wait_for=".match, .event")
        if not html:
            return []

        soup = self._parse_with_soup(html)
        matches = []

        for match_elem in soup.select("[data-test='match'], .match-item, .event-card"):
            try:
                home = match_elem.select_one(".home-team, .team-home, .participant--home")
                away = match_elem.select_one(".away-team, .team-away, .participant--away")
                time_elem = match_elem.select_one(".match-time, .event-time, .kickoff")

                if not home or not away:
                    continue

                matches.append({
                    "id": f"betclic_{home.get_text(strip=True)}_{away.get_text(strip=True)}",
                    "home_team": home.get_text(strip=True),
                    "away_team": away.get_text(strip=True),
                    "date": date.today().strftime("%Y-%m-%d"),
                    "time": time_elem.get_text(strip=True) if time_elem else None,
                    "status": "scheduled",
                    "source": "betclic",
                })
            except Exception as e:
                self.logger.debug(f"Betclic parse error: {e}")

        return matches

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        """Get odds from Betclic."""
        if not home_team or not away_team:
            return []

        url = f"{self.BASE_URL}/paris-football"
        html = self._fetch_page(url)
        if not html:
            return []

        soup = self._parse_with_soup(html)
        odds = []

        for match_elem in soup.select("[data-test='match'], .match-item"):
            try:
                home_elem = match_elem.select_one(".home-team, .team-home")
                away_elem = match_elem.select_one(".away-team, .team-away")

                if not home_elem or not away_elem:
                    continue

                h_name = home_elem.get_text(strip=True).lower()
                a_name = away_elem.get_text(strip=True).lower()

                if home_team.lower() in h_name and away_team.lower() in a_name:
                    # Found the match, extract odds
                    odd_home = match_elem.select_one(".odd-home, .price--home, [data-selection='1']")
                    odd_draw = match_elem.select_one(".odd-draw, .price--draw, [data-selection='X']")
                    odd_away = match_elem.select_one(".odd-away, .price--away, [data-selection='2']")
                    odd_over = match_elem.select_one(".over-2-5, .market-over")
                    odd_under = match_elem.select_one(".under-2-5, .market-under")

                    match_odds = {"provider": "betclic", "fixture_id": fixture_id}
                    if odd_home:
                        match_odds["home_odds"] = float(odd_home.get_text(strip=True).replace(",", "."))
                    if odd_draw:
                        match_odds["draw_odds"] = float(odd_draw.get_text(strip=True).replace(",", "."))
                    if odd_away:
                        match_odds["away_odds"] = float(odd_away.get_text(strip=True).replace(",", "."))
                    if odd_over:
                        match_odds["over_2_5"] = float(odd_over.get_text(strip=True).replace(",", "."))
                    if odd_under:
                        match_odds["under_2_5"] = float(odd_under.get_text(strip=True).replace(",", "."))
                    odds.append(match_odds)
                    break
            except Exception as e:
                self.logger.debug(f"Betclic odds parse error: {e}")

        return odds

    def get_standings(self, league_id: str, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        return []

    def health_check(self) -> bool:
        html = self._fetch_page(self.BASE_URL)
        return html is not None


class WinamaxClient(BaseScraper):
    """Winamax.fr API client for odds and fixtures."""

    BASE_URL = "https://www.winamax.fr"
    API_URL = "https://api.winamax.fr"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from Winamax API."""
        # Winamax has public API endpoints
        url = f"{self.API_URL}/api/v1/sports/football/matches"
        data = self._fetch_json(url)
        if not data:
            return []

        matches = []
        for match in data.get("matches", []):
            try:
                home = match.get("homeTeam", {}).get("name", "")
                away = match.get("awayTeam", {}).get("name", "")
                start_time = match.get("startTime", "")
                match_id = match.get("id", "")

                if not home or not away:
                    continue

                matches.append({
                    "id": f"winamax_{match_id}",
                    "home_team": home,
                    "away_team": away,
                    "date": start_time[:10] if start_time else date.today().strftime("%Y-%m-%d"),
                    "time": start_time[11:16] if len(start_time) > 11 else None,
                    "status": "scheduled",
                    "source": "winamax",
                })
            except Exception as e:
                self.logger.debug(f"Winamax fixture parse error: {e}")

        return matches

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        """Get odds from Winamax API."""
        url = f"{self.API_URL}/api/v1/sports/football/odds"
        data = self._fetch_json(url)
        if not data:
            return []

        odds = []
        for match in data.get("matches", []):
            try:
                home = match.get("homeTeam", {}).get("name", "").lower()
                away = match.get("awayTeam", {}).get("name", "").lower()
                match_id = match.get("id", "")

                if home_team and away_team:
                    if home_team.lower() not in home or away_team.lower() not in away:
                        continue

                match_odds = match.get("odds", {})
                if match_odds:
                    odds.append({
                        "provider": "winamax",
                        "fixture_id": match_id,
                        "home_odds": match_odds.get("1"),
                        "draw_odds": match_odds.get("X"),
                        "away_odds": match_odds.get("2"),
                        "over_2_5": match_odds.get("over_2.5"),
                        "under_2_5": match_odds.get("under_2.5"),
                        "btts_yes": match_odds.get("btts_yes"),
                        "btts_no": match_odds.get("btts_no"),
                    })
            except Exception as e:
                self.logger.debug(f"Winamax odds parse error: {e}")

        return odds

    def get_standings(self, league_id: str, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        return []

    def health_check(self) -> bool:
        data = self._fetch_json(f"{self.API_URL}/api/v1/sports/football/matches")
        return data is not None


class Bet365Client(BaseScraper):
    """Bet365 odds scraper (requires account for full access)."""

    BASE_URL = "https://www.bet365.com"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Bet365 requires authentication for fixtures."""
        # Public fixtures page without odds
        url = f"{self.BASE_URL}/sports/football"
        html = self._fetch_page(url)
        if not html:
            return []

        soup = self._parse_with_soup(html)
        matches = []

        for match_elem in soup.select(".gl-Market_General, .src-ParticipantFixtureDetailsHigher"):
            try:
                # Bet365 structure is complex and varies
                pass
            except Exception as e:
                self.logger.debug(f"Bet365 parse error: {e}")

        return []

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        """Bet365 odds require authenticated session."""
        # Without login, odds are limited
        return []

    def get_standings(self, league_id: str, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        return []

    def health_check(self) -> bool:
        html = self._fetch_page(self.BASE_URL)
        return html is not None


class UnibetClient(BaseScraper):
    """Unibet.fr odds client."""

    BASE_URL = "https://www.unibet.fr"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from Unibet football page."""
        url = f"{self.BASE_URL}/fr/sports/football"
        html = self._fetch_page(url, wait_for=".event-row, .match-item")
        if not html:
            return []

        soup = self._parse_with_soup(html)
        matches = []

        for match_elem in soup.select(".event-row, .match-item"):
            try:
                home = match_elem.select_one("[data-test-id*='home'], .home-team")
                away = match_elem.select_one("[data-test-id*='away'], .away-team")
                time_elem = match_elem.select_one(".event-time, .match-time")

                if not home or not away:
                    continue

                matches.append({
                    "id": f"unibet_{home.get_text(strip=True)}_{away.get_text(strip=True)}",
                    "home_team": home.get_text(strip=True),
                    "away_team": away.get_text(strip=True),
                    "date": date.today().strftime("%Y-%m-%d"),
                    "time": time_elem.get_text(strip=True) if time_elem else None,
                    "status": "scheduled",
                    "source": "unibet",
                })
            except Exception as e:
                self.logger.debug(f"Unibet parse error: {e}")

        return matches

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        """Get odds from Unibet."""
        if not home_team or not away_team:
            return []

        url = f"{self.BASE_URL}/fr/sports/football"
        html = self._fetch_page(url)
        if not html:
            return []

        soup = self._parse_with_soup(html)
        odds = []

        for match_elem in soup.select(".event-row"):
            try:
                home_elem = match_elem.select_one("[data-test-id*='home'], .home-team")
                away_elem = match_elem.select_one("[data-test-id*='away'], .away-team")

                if not home_elem or not away_elem:
                    continue

                h_name = home_elem.get_text(strip=True).lower()
                a_name = away_elem.get_text(strip=True).lower()

                if home_team.lower() in h_name and away_team.lower() in a_name:
                    match_odds = {"provider": "unibet", "fixture_id": fixture_id}

                    odd_home = match_elem.select_one("[data-odd*='1'], .odd-home")
                    odd_draw = match_elem.select_one("[data-odd*='X'], .odd-draw")
                    odd_away = match_elem.select_one("[data-odd*='2'], .odd-away")

                    if odd_home:
                        match_odds["home_odds"] = float(odd_home.get_text(strip=True).replace(",", "."))
                    if odd_draw:
                        match_odds["draw_odds"] = float(odd_draw.get_text(strip=True).replace(",", "."))
                    if odd_away:
                        match_odds["away_odds"] = float(odd_away.get_text(strip=True).replace(",", "."))

                    odds.append(match_odds)
                    break
            except Exception as e:
                self.logger.debug(f"Unibet odds parse error: {e}")

        return odds

    def get_standings(self, league_id: str, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        return []

    def health_check(self) -> bool:
        html = self._fetch_page(self.BASE_URL)
        return html is not None


class PinnacleClient(BaseProvider):
    """Pinnacle API client - sharp bookmaker with high limits."""

    BASE_URL = "https://api.pinnacle.com/v1"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self._auth = (config.api_key, "")  # API key as username, empty password

    def _make_request(self, endpoint: str, params: Optional[Dict] = None) -> ProviderResponse:
        url = f"{self.config.base_url.rstrip('/')}/{endpoint.lstrip('/')}"

        start_time = time.time()
        try:
            self._rate_limit()
            response = self._session.get(url, params=params, auth=self._auth, timeout=self.config.timeout)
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
        """Get fixtures from Pinnacle."""
        endpoint = "fixtures"
        params = {"sport_id": 29}  # Soccer

        if date_from:
            params["since"] = int(datetime.fromisoformat(date_from).timestamp())
        if date_to:
            params["until"] = int(datetime.fromisoformat(date_to).timestamp())
        if league_ids:
            params["league_ids"] = ",".join(str(l) for l in league_ids)

        response = self._make_request(endpoint, params)
        if response.success:
            return response.data.get("fixtures", [])
        return []

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[int] = None,
        markets: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get odds from Pinnacle."""
        if not fixture_id:
            return []

        endpoint = f"odds"
        params = {"fixture_ids": fixture_id}
        if markets:
            params["market_types"] = ",".join(markets)

        response = self._make_request(endpoint, params)
        if response.success:
            return response.data.get("odds", [])
        return []

    def get_standings(self, league_id: int, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        endpoint = "live"
        params = {"sport_id": 29}
        response = self._make_request(endpoint, params)
        if response.success:
            return response.data.get("fixtures", [])
        return []

    def health_check(self) -> bool:
        response = self._make_request("sports", {"sport_id": 29})
        return response.success


# Import time for PinnacleClient
import time