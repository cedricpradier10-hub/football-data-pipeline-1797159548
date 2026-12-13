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
from .aggregators import CloudflareBypassMixin


class BetclicClient(BaseScraper):
    """Betclic.fr scraper for odds and fixtures.

    Updated selectors for Angular-based site (Betclic v2024+):
    - Match container: [data-qa="event-card"]
    - Team names: [data-qa="contestant-1-label"] (home), [data-qa="contestant-2-label"] (away)
    - Scores: [data-qa="scoreboard-home-score"], [data-qa="scoreboard-away-score"]
    - Date/time: [data-qa="scoreboard-date"], [data-qa="scoreboard-hour"]
    - Odds: [data-qa="market-selection"] -> [data-qa="odds-value"] + [data-qa="odds-label"]
    - Ligue URLs: {ligue_1: "ligue-1-mcdonald-s-c4", premier_league: "angl-premier-league-c3", ...}
    """

    BASE_URL = "https://www.betclic.fr"

    # Ligue URLs spécifiques Betclic (basées sur la structure data-qa href)
    LEAGUE_URLS = {
        "ligue_1": "ligue-1-mcdonald-s-c4",
        "premier_league": "angl-premier-league-c3",
        "la_liga": "espagne-laliga-c7",
        "bundesliga": "allemagne-bundesliga-c5",
        "serie_a": "italie-serie-a-c6",
    }
    # Reverse mapping: URL -> ligue_key
    LEAGUE_URL_TO_KEY = {v: k for k, v in LEAGUE_URLS.items()}

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None,
        league_keys: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from Betclic football page for specified leagues.

        Accepts either league_keys (e.g. "premier_league") or league_ids (URL strings).
        """
        # Determine which keys to use
        if league_keys:
            leagues_to_check = league_keys
            # Convert league_keys to league_ids (URLs) using reverse mapping
            leagues_to_check_ids = []
            for key in leagues_to_check:
                url = self.LEAGUE_URLS.get(key)
                if url:
                    leagues_to_check_ids.append(url)
                else:
                    # Try direct URL match
                    leagues_to_check_ids.append(key)
        elif league_ids:
            leagues_to_check_ids = league_ids
            # Try to convert URLs back to keys for logging
            leagues_to_check = [self.LEAGUE_URL_TO_KEY.get(lid, lid) for lid in league_ids]
        else:
            leagues_to_check_ids = list(self.LEAGUE_URLS.values())
            leagues_to_check = list(self.LEAGUE_URLS.keys())

        all_matches = []

        for ligue_key in leagues_to_check:
            # Find the URL for this key
            league_url = self.LEAGUE_URLS.get(ligue_key)
            if not league_url:
                # Try direct match if ligue_key looks like a URL
                league_url = ligue_key

            url = f"{self.BASE_URL}/football-sfootball/{league_url}"
            html = self._fetch_page(url, wait_for='[data-qa="event-card"]')
            if not html:
                continue

            soup = self._parse_with_soup(html)
            match_result = self._parse_match_element(soup, ligue_key)  # Parse first match element as example
            # Parse all matches
            for match_elem in soup.select('[data-qa="event-card"]'):
                parsed = self._parse_match_element(match_elem, ligue_key)
                if parsed:
                    all_matches.append(parsed)

        return all_matches

    def _parse_match_element(self, match_elem, ligue_key):
        """Parse a single match element from Betclic HTML."""
        try:
            # Get team names from scoreboard
            home_elem = match_elem.select_one('[data-qa="contestant-1-label"]')
            away_elem = match_elem.select_one('[data-qa="contestant-2-label"]')

            if not home_elem or not away_elem:
                return None

            home_team = home_elem.get_text(strip=True)
            away_team = away_elem.get_text(strip=True)

            # Get date/time
            date_elem = match_elem.select_one('[data-qa="scoreboard-date"]')
            time_elem = match_elem.select_one('[data-qa="scoreboard-hour"]')

            # Get scores if available
            home_score_elem = match_elem.select_one('[data-qa="scoreboard-home-score"]')
            away_score_elem = match_elem.select_one('[data-qa="scoreboard-away-score"]')

            match_id = match_elem.get('data-match-id', '')

            status = "scheduled"
            if home_score_elem and away_score_elem:
                status = "finished"

            return {
                "id": f"betclic_{match_id}" if match_id else f"betclic_{home_team}_{away_team}_{ligue_key}",
                "home_team": home_team,
                "away_team": away_team,
                "date": date_elem.get_text(strip=True) if date_elem else date.today().strftime("%Y-%m-%d"),
                "time": time_elem.get_text(strip=True) if time_elem else None,
                "status": status,
                "source": "betclic",
                "league_key": ligue_key,
                "home_score": int(home_score_elem.get_text(strip=True)) if home_score_elem else None,
                "away_score": int(away_score_elem.get_text(strip=True)) if away_score_elem else None,
            }
        except Exception as e:
            self.logger.debug(f"Betclic parse error for {ligue_key}: {e}")
            return None

        soup = self._parse_with_soup(html)
        matches = []

        for match_elem in soup.select('[data-qa="event-card"]'):
            try:
                # Get team names from scoreboard
                home_elem = match_elem.select_one('[data-qa="contestant-1-label"]')
                away_elem = match_elem.select_one('[data-qa="contestant-2-label"]')

                if not home_elem or not away_elem:
                    continue

                home_team = home_elem.get_text(strip=True)
                away_team = away_elem.get_text(strip=True)

                # Get date/time
                date_elem = match_elem.select_one('[data-qa="scoreboard-date"]')
                time_elem = match_elem.select_one('[data-qa="scoreboard-hour"]')

                # Get scores if available
                home_score_elem = match_elem.select_one('[data-qa="scoreboard-home-score"]')
                away_score_elem = match_elem.select_one('[data-qa="scoreboard-away-score"]')

                match_id = match_elem.get('data-match-id', '')

                status = "scheduled"
                if home_score_elem and away_score_elem:
                    status = "finished"

                matches.append({
                    "id": f"betclic_{match_id}" if match_id else f"betclic_{home_team}_{away_team}",
                    "home_team": home_team,
                    "away_team": away_team,
                    "date": date_elem.get_text(strip=True) if date_elem else date.today().strftime("%Y-%m-%d"),
                    "time": time_elem.get_text(strip=True) if time_elem else None,
                    "status": status,
                    "source": "betclic",
                    "home_score": int(home_score_elem.get_text(strip=True)) if home_score_elem else None,
                    "away_score": int(away_score_elem.get_text(strip=True)) if away_score_elem else None,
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
        html = self._fetch_page(url, wait_for='[data-qa="event-card"]')
        if not html:
            return []

        soup = self._parse_with_soup(html)
        odds = []

        for match_elem in soup.select('[data-qa="event-card"]'):
            try:
                home_elem = match_elem.select_one('[data-qa="contestant-1-label"]')
                away_elem = match_elem.select_one('[data-qa="contestant-2-label"]')

                if not home_elem or not away_elem:
                    continue

                h_name = home_elem.get_text(strip=True).lower()
                a_name = away_elem.get_text(strip=True).lower()

                # Match teams (fuzzy match)
                if home_team.lower() not in h_name or away_team.lower() not in a_name:
                    continue

                # Extract odds from market-selection buttons
                match_odds = {"provider": "betclic", "fixture_id": fixture_id}

                for market_btn in match_elem.select('[data-qa="market-selection"]'):
                    odd_label = market_btn.select_one('[data-qa="odds-label"]')
                    odd_value = market_btn.select_one('[data-qa="odds-value"]')

                    if not odd_value:
                        continue

                    label_text = odd_label.get_text(strip=True) if odd_label else ""
                    value_text = odd_value.get_text(strip=True).replace(",", ".")

                    try:
                        odd_val = float(value_text)
                    except ValueError:
                        continue

                    # Map label to market type (Betclic uses team names for 1X2)
                    # home team name -> home_odds, "Nul" -> draw_odds, away team name -> away_odds
                    label_lower = label_text.lower()
                    home_lower = home_team.lower()
                    away_lower = away_team.lower()

                    if home_lower in label_lower or label_lower in home_lower:
                        match_odds["home_odds"] = odd_val
                    elif "nul" in label_lower:
                        match_odds["draw_odds"] = odd_val
                    elif away_lower in label_lower or label_lower in away_lower:
                        match_odds["away_odds"] = odd_val
                    elif "over" in label_lower or "plus" in label_lower:
                        match_odds["over_2_5"] = odd_val
                    elif "under" in label_lower or "moins" in label_lower:
                        match_odds["under_2_5"] = odd_val

                if any(k in match_odds for k in ["home_odds", "draw_odds", "away_odds"]):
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


class PMUClient(BaseScraper):
    """PMU.fr odds client - French national bookmaker."""

    BASE_URL = "https://www.pmu.fr"
    API_URL = "https://www.pmu.fr/services"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from PMU football page."""
        url = f"{self.BASE_URL}/paris-sportifs/football"
        html = self._fetch_page(url, wait_for=".match-card, .event-item")
        if not html:
            return []

        soup = self._parse_with_soup(html)
        matches = []

        for match_elem in soup.select(".match-card, .event-item, .competition-match"):
            try:
                home = match_elem.select_one(".team-home, .home-team, .participant-home")
                away = match_elem.select_one(".team-away, .away-team, .participant-away")
                time_elem = match_elem.select_one(".event-time, .match-time, .kickoff-time")

                if not home or not away:
                    continue

                matches.append({
                    "id": f"pmu_{home.get_text(strip=True)}_{away.get_text(strip=True)}",
                    "home_team": home.get_text(strip=True),
                    "away_team": away.get_text(strip=True),
                    "date": date.today().strftime("%Y-%m-%d"),
                    "time": time_elem.get_text(strip=True) if time_elem else None,
                    "status": "scheduled",
                    "source": "pmu",
                })
            except Exception as e:
                self.logger.debug(f"PMU parse error: {e}")

        return matches

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        """Get odds from PMU.fr."""
        if not home_team or not away_team:
            return []

        url = f"{self.BASE_URL}/paris-sportifs/football"
        html = self._fetch_page(url)
        if not html:
            return []

        soup = self._parse_with_soup(html)
        odds = []

        for match_elem in soup.select(".match-card, .event-item"):
            try:
                home_elem = match_elem.select_one(".team-home, .home-team")
                away_elem = match_elem.select_one(".team-away, .away-team")

                if not home_elem or not away_elem:
                    continue

                h_name = home_elem.get_text(strip=True).lower()
                a_name = away_elem.get_text(strip=True).lower()

                if home_team.lower() in h_name and away_team.lower() in a_name:
                    match_odds = {"provider": "pmu", "fixture_id": fixture_id}

                    odd_home = match_elem.select_one(".odd-home, .price-home, [data-outcome='1']")
                    odd_draw = match_elem.select_one(".odd-draw, .price-draw, [data-outcome='X']")
                    odd_away = match_elem.select_one(".odd-away, .price-away, [data-outcome='2']")
                    odd_over = match_elem.select_one(".over-2-5, .total-over")
                    odd_under = match_elem.select_one(".under-2-5, .total-under")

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
                self.logger.debug(f"PMU odds parse error: {e}")

        return odds

    def get_standings(self, league_id: str, season_id: Optional[int] = None) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        return []

    def health_check(self) -> bool:
        html = self._fetch_page(self.BASE_URL)
        return html is not None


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


class UnibetClient(CloudflareBypassMixin, BaseScraper):
    """Unibet.fr odds client.

    Updated selectors for Unibet Angular site (v2024+):
    - Event container: psel-event-main (custom tag with class="psel-event")
    - Event link: a.psel-event__link
    - Competition name: p.psel-event-info__competition
    - Date/time: time.psel-timer
    - Team names: span.psel-opponent__name
    - Scoreboard: div.psel-scoreboard
    - Odds: data-odd attributes on market buttons
    """

    BASE_URL = "https://www.unibet.fr"

    def __init__(self, config: ProviderConfig):
        CloudflareBypassMixin.__init__(self, config)
        BaseScraper.__init__(self, config)
        self._use_selenium = True

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from Unibet football page."""
        url = f"{self.BASE_URL}/fr/sports/football"
        html = self._fetch_page_with_retry(url, wait_for="psel-event-main", max_retries=3)
        if not html:
            return []

        soup = self._parse_with_soup(html)
        matches = []

        # Custom tag: <psel-event-main class="psel-event">
        for match_elem in soup.find_all("psel-event-main", class_="psel-event"):
            try:
                # Get teams from scoreboard
                opponent_elems = match_elem.select(".psel-opponent__name")
                if len(opponent_elems) < 2:
                    continue

                home_team = opponent_elems[0].get_text(strip=True)
                away_team = opponent_elems[1].get_text(strip=True)

                # Get competition and date
                competition_elem = match_elem.select_one(".psel-event-info__competition")
                date_elem = match_elem.select_one(".psel-timer")

                # Get scoreboard for finished matches
                scoreboard = match_elem.select_one(".psel-scoreboard")
                home_score = None
                away_score = None
                if scoreboard:
                    score_contestants = scoreboard.select(".psel-opponent__name")
                    if len(score_contestants) >= 2:
                        try:
                            home_score = int(score_contestants[0].get_text(strip=True))
                            away_score = int(score_contestants[1].get_text(strip=True))
                        except ValueError:
                            home_score = None
                            away_score = None

                if not home_team or not away_team:
                    continue

                # Parse time from psel-timer
                match_time = date_elem.get_text(strip=True) if date_elem else None

                matches.append({
                    "id": f"unibet_{home_team}_{away_team}",
                    "home_team": home_team,
                    "away_team": away_team,
                    "date": date.today().strftime("%Y-%m-%d"),
                    "time": match_time,
                    "status": "finished" if home_score is not None and away_score is not None else "scheduled",
                    "source": "unibet",
                    "home_score": home_score,
                    "away_score": away_score,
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
        """Get odds from Unibet using modern Angular selectors.

        Odds structure in HTML:
        <table class="psel-market psel-market--row-col">
          <tbody>
            <tr>
              <td class="psel-market__outcome">
                <psel-outcome>
                  <button ... class="psel-outcome psel-outcome--rating">
                    <span class="psel-outcome__label">Home Team</span>
                    <span class="psel-outcome__data">2,00</span>
                  </button>
                </psel-outcome>
              </td>
              ...
            </tr>
          </tbody>
        </table>
        """
        if not home_team or not away_team:
            return []

        url = f"{self.BASE_URL}/fr/sports/football"
        html = self._fetch_page_with_retry(url, wait_for="psel-event-main", max_retries=3)
        if not html:
            return []

        soup = self._parse_with_soup(html)
        odds = []

        # Custom tag: <psel-event-main class="psel-event">
        for match_elem in soup.find_all("psel-event-main", class_="psel-event"):
            try:
                # Get teams from scoreboard
                opponent_elems = match_elem.select(".psel-opponent__name")
                if len(opponent_elems) < 2:
                    continue

                h_name = opponent_elems[0].get_text(strip=True).lower()
                a_name = opponent_elems[1].get_text(strip=True).lower()

                # Match teams (fuzzy match) - handle encoding differences
                def normalize_name(name: str) -> str:
                    import unicodedata
                    # Remove accents and special chars
                    normalized = unicodedata.normalize('NFD', name.lower())
                    normalized = ''.join(c for c in normalized if unicodedata.category(c) != 'Mn')
                    # Remove non-alphanumeric except spaces
                    normalized = ''.join(c for c in normalized if c.isalnum() or c.isspace())
                    return normalized.strip()

                h_norm = normalize_name(h_name)
                a_norm = normalize_name(a_name)
                home_norm = normalize_name(home_team)
                away_norm = normalize_name(away_team)

                if home_norm not in h_norm or away_norm not in a_norm:
                    continue

                # Extract odds from market table
                match_odds = {"provider": "unibet", "fixture_id": fixture_id}

                # Find market table
                market_table = match_elem.select_one(".psel-market.psel-market--row-col")
                if not market_table:
                    continue

                # Extract odds from outcome buttons
                for outcome_btn in market_table.select(".psel-outcome.psel-outcome--rating"):
                    try:
                        label_elem = outcome_btn.select_one(".psel-outcome__label")
                        value_elem = outcome_btn.select_one(".psel-outcome__data")

                        if not label_elem or not value_elem:
                            continue

                        label = label_elem.get_text(strip=True).lower()
                        value = value_elem.get_text(strip=True).replace(",", ".")

                        try:
                            odd_val = float(value)
                        except ValueError:
                            continue

                        # Map label to market type
                        if any(kw in label for kw in ["1", "home", "victoire", h_name]):
                            match_odds["home_odds"] = odd_val
                        elif any(kw in label for kw in ["x", "n", "nul", "draw"]):
                            match_odds["draw_odds"] = odd_val
                        elif any(kw in label for kw in ["2", "away", a_name]):
                            match_odds["away_odds"] = odd_val
                    except Exception as e:
                        self.logger.debug(f"Unibet odds button parse error: {e}")
                        continue

                if any(k in match_odds for k in ["home_odds", "draw_odds", "away_odds"]):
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
        """Check Unibet football page accessibility."""
        html = self._fetch_page_with_retry(f"{self.BASE_URL}/fr/sports/football",
                                            wait_for="psel-event-main", max_retries=2)
        return html is not None and "psel-event-main" in html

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