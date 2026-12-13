"""
Base Web Scraper for Football Data
Supports Selenium/undetected-chromedriver for anti-bot sites.
"""

import json
import logging
import random
import time
from abc import abstractmethod
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from .base_provider import BaseProvider, ProviderConfig, ProviderType, ProviderResponse


class BaseScraper(BaseProvider):
    """Base class for web scrapers with anti-bot handling."""

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self.logger = logging.getLogger(f"scraper.{config.name}")
        self._driver = None
        # Disable Selenium by default due to Chrome version issues
        # Enable only if explicitly requested via config
        self._use_selenium = getattr(config, 'use_selenium', False)

    def _get_selenium_driver(self):
        """Get or create Selenium WebDriver with undetected-chromedriver."""
        if self._driver is None and self._use_selenium:
            try:
                import undetected_chromedriver as uc
                options = uc.ChromeOptions()
                options.add_argument("--headless=new")
                options.add_argument("--no-sandbox")
                options.add_argument("--disable-dev-shm-usage")
                options.add_argument("--disable-gpu")
                options.add_argument("--window-size=1920,1080")
                options.add_argument("--disable-blink-features=AutomationControlled")
                options.add_argument(f"--user-agent={self.config.headers.get('User-Agent', 'Mozilla/5.0')}")

                # Try explicit version 158 for Chrome 158.x (current system version)
                # undetected-chromedriver 3.5.5 bundles ChromeDriver 159, need explicit version_main=158
                self._driver = uc.Chrome(options=options, version_main=158)
                self._driver.set_page_load_timeout(self.config.timeout)
                self.logger.info(f"Selenium driver initialized with version_main=158 for {self.config.name}")
            except ImportError:
                self.logger.warning("undetected-chromedriver not installed, falling back to requests")
                self._use_selenium = False
            except Exception as e:
                error_str = str(e).lower()
                if "version" in error_str and "chrome" in error_str:
                    self.logger.warning(f"Chrome version 158 failed, trying auto-detect: {e}")
                    try:
                        import undetected_chromedriver as uc
                        options = uc.ChromeOptions()
                        options.add_argument("--headless=new")
                        options.add_argument("--no-sandbox")
                        options.add_argument("--disable-dev-shm-usage")
                        options.add_argument("--disable-gpu")
                        options.add_argument("--window-size=1920,1080")
                        options.add_argument("--disable-blink-features=AutomationControlled")
                        options.add_argument(f"--user-agent={self.config.headers.get('User-Agent', 'Mozilla/5.0')}")
                        # Fallback to auto-detect
                        self._driver = uc.Chrome(options=options, version_main=None)
                        self._driver.set_page_load_timeout(self.config.timeout)
                        self.logger.info(f"Selenium driver initialized with auto-detect for {self.config.name}")
                    except Exception as e2:
                        self.logger.warning(f"Auto-detect also failed, falling back to requests: {e2}")
                        self._use_selenium = False
                else:
                    self.logger.error(f"Failed to init Selenium: {e}")
                    self._use_selenium = False
                self._driver = None
        return self._driver

    def _fetch_page(self, url: str, wait_for: Optional[str] = None) -> Optional[str]:
        """Fetch page content using requests or Selenium."""
        # If wait_for is specified, use Selenium directly (page needs JS rendering)
        if wait_for and self._use_selenium:
            driver = self._get_selenium_driver()
            if driver:
                try:
                    driver.get(url)
                    from selenium.webdriver.support.ui import WebDriverWait
                    from selenium.webdriver.support import expected_conditions as EC
                    from selenium.webdriver.common.by import By
                    WebDriverWait(driver, 15).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, wait_for))
                    )

                    # Check for Cloudflare challenge
                    if "challenge" in driver.page_source.lower() or "cf-browser-verification" in driver.page_source:
                        self.logger.warning(f"Cloudflare challenge detected on {url}")
                        time.sleep(5)  # Wait for challenge to resolve

                    return driver.page_source
                except Exception as e:
                    self.logger.error(f"Selenium error for {url}: {e}")

        # Try requests first (for simple pages or when wait_for not specified)
        try:
            self._rate_limit()
            response = self._session.get(url, timeout=self.config.timeout)
            self._request_count += 1

            if response.status_code == 200:
                # If wait_for was specified but Selenium unavailable, check if content has expected elements
                if wait_for:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(response.text, 'html.parser')
                    if not soup.select(wait_for):
                        self.logger.warning(f"wait_for selector '{wait_for}' not found in requests response, trying Selenium")
                        if self._use_selenium:
                            return self._fetch_page_with_selenium(url, wait_for)
                return response.text
            elif response.status_code == 429:
                self._status = ProviderStatus.RATE_LIMITED
            elif response.status_code in (401, 403):
                self._status = ProviderStatus.AUTH_ERROR
        except Exception as e:
            self.logger.debug(f"Requests failed for {url}: {e}")

        # Fallback to Selenium if enabled
        if self._use_selenium:
            return self._fetch_page_with_selenium(url, wait_for)

        return None

    def _fetch_page_with_selenium(self, url: str, wait_for: Optional[str] = None) -> Optional[str]:
        """Fetch page using Selenium."""
        if not self._use_selenium:
            return None
        driver = self._get_selenium_driver()
        if not driver:
            return None
        try:
            driver.get(url)
            if wait_for:
                from selenium.webdriver.support.ui import WebDriverWait
                from selenium.webdriver.support import expected_conditions as EC
                from selenium.webdriver.common.by import By
                WebDriverWait(driver, 15).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, wait_for))
                )
            else:
                time.sleep(random.uniform(2, 4))

            # Check for Cloudflare challenge
            if "challenge" in driver.page_source.lower() or "cf-browser-verification" in driver.page_source:
                self.logger.warning(f"Cloudflare challenge detected on {url}")
                time.sleep(5)  # Wait for challenge to resolve

            return driver.page_source
        except Exception as e:
            self.logger.error(f"Selenium error for {url}: {e}")
            return None

    def _fetch_json(self, url: str) -> Optional[Dict]:
        """Fetch JSON endpoint."""
        try:
            self._rate_limit()
            response = self._session.get(url, timeout=self.config.timeout)
            self._request_count += 1
            if response.status_code == 200:
                return response.json()
        except Exception as e:
            self.logger.error(f"JSON fetch error for {url}: {e}")
        return None

    def _parse_with_soup(self, html: str) -> BeautifulSoup:
        """Parse HTML with BeautifulSoup."""
        return BeautifulSoup(html, "html.parser")

    def _human_delay(self, mean: float = 3.0, std: float = 1.0):
        """Human-like random delay."""
        delay = max(random.gauss(mean, std), 0.5)
        time.sleep(delay)

    def close(self):
        """Close Selenium driver."""
        if self._driver:
            try:
                self._driver.quit()
                self._driver = None
            except Exception:
                pass
        super().close()


class FlashScoreScraper(BaseScraper):
    """FlashScore scraper for fixtures, live scores, standings."""

    BASE_URL = "https://www.flashscore.fr"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from FlashScore."""
        if not date_from:
            date_from = date.today().strftime("%Y-%m-%d")
        if not date_to:
            date_to = date_from

        all_matches = []
        target_leagues = league_ids or ["england/premier-league", "france/ligue-1", "germany/bundesliga",
                                         "italy/serie-a", "spain/laliga"]

        for league in target_leagues:
            url = f"{self.BASE_URL}/football/{league}/fixtures"
            html = self._fetch_page(url, wait_for=".event__match")
            if not html:
                continue

            soup = self._parse_with_soup(html)
            matches = self._parse_fixtures(soup, league)
            all_matches.extend(matches)
            self._human_delay()

        return all_matches

    def _parse_fixtures(self, soup: BeautifulSoup, league: str) -> List[Dict]:
        """Parse fixtures from FlashScore page (updated for current HTML structure)."""
        matches = []
        # FlashScore structure: .event__match elements
        for match_elem in soup.select(".event__match"):
            try:
                # Home team: .event__homeParticipant .wcl-name_jjfMf
                home_elem = match_elem.select_one(".event__homeParticipant .wcl-name_jjfMf")
                # Away team: .event__awayParticipant .wcl-name_jjfMf
                away_elem = match_elem.select_one(".event__awayParticipant .wcl-name_jjfMf")

                # Time/Stage: .event__stageTime .wcl-stageContent_fuKCx
                time_elem = match_elem.select_one(".event__stageTime .wcl-stageContent_fuKCx")

                # Scores: .event__score.event__score--home and .event__score.event__score--away
                home_score_elem = match_elem.select_one(".event__score.event__score--home")
                away_score_elem = match_elem.select_one(".event__score.event__score--away")

                if not home_elem or not away_elem:
                    # Fallback to old selectors
                    home_elem = match_elem.select_one(".event__participant--home")
                    away_elem = match_elem.select_one(".event__participant--away")
                    time_elem = time_elem or match_elem.select_one(".event__time")

                if not home_elem or not away_elem:
                    continue

                home_team = home_elem.get_text(strip=True)
                away_team = away_elem.get_text(strip=True)

                match = {
                    "id": f"flashscore_{league}_{home_team}_{away_team}",
                    "home_team": home_team,
                    "away_team": away_team,
                    "date": date.today().strftime("%Y-%m-%d"),
                    "time": time_elem.get_text(strip=True) if time_elem else None,
                    "league": league,
                    "status": "finished" if (home_score_elem and away_score_elem) else "scheduled",
                    "source": "flashscore",
                }

                if home_score_elem and away_score_elem:
                    try:
                        match["home_score"] = int(home_score_elem.get_text(strip=True))
                        match["away_score"] = int(away_score_elem.get_text(strip=True))
                        match["status"] = "finished"
                    except ValueError:
                        pass

                matches.append(match)

            except Exception as e:
                self.logger.debug(f"Parse error: {e}")

        return matches

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        """Get odds from FlashScore (limited - requires specific match page)."""
        # FlashScore odds are on match detail pages
        return []

    def get_standings(
        self,
        league_id: str,
        season_id: Optional[int] = None
    ) -> List[Dict]:
        """Get standings from FlashScore."""
        url = f"{self.BASE_URL}/football/{league_id}/standings"
        html = self._fetch_page(url, wait_for=".table__row")
        if not html:
            return []

        soup = self._parse_with_soup(html)
        standings = []

        for row in soup.select(".table__row--standings"):
            try:
                position = row.select_one(".table__cell--position")
                team = row.select_one(".table__cell--team")
                played = row.select_one(".table__cell--played")
                won = row.select_one(".table__cell--won")
                drawn = row.select_one(".table__cell--drawn")
                lost = row.select_one(".table__cell--lost")
                goals = row.select_one(".table__cell--goals")
                points = row.select_one(".table__cell--points")

                if not team:
                    continue

                standings.append({
                    "position": int(position.get_text(strip=True)) if position else 0,
                    "team_name": team.get_text(strip=True),
                    "played": int(played.get_text(strip=True)) if played else 0,
                    "won": int(won.get_text(strip=True)) if won else 0,
                    "drawn": int(drawn.get_text(strip=True)) if drawn else 0,
                    "lost": int(lost.get_text(strip=True)) if lost else 0,
                    "goals_for": 0,
                    "goals_against": 0,
                    "points": int(points.get_text(strip=True)) if points else 0,
                })
            except Exception as e:
                self.logger.debug(f"Standings parse error: {e}")

        return standings

    def get_livescores(self) -> List[Dict]:
        """Get live scores from FlashScore homepage."""
        url = f"{self.BASE_URL}/"
        html = self._fetch_page(url, wait_for=".event__match--live")
        if not html:
            return []

        soup = self._parse_with_soup(html)
        live_matches = []

        for match_elem in soup.select(".event__match--live, .event__match--live ~ .event__match"):
            try:
                home = match_elem.select_one(".event__participant--home")
                away = match_elem.select_one(".event__participant--away")
                score = match_elem.select_one(".event__scores")
                time_elem = match_elem.select_one(".event__time")

                if not home or not away:
                    continue

                live_matches.append({
                    "home_team": home.get_text(strip=True),
                    "away_team": away.get_text(strip=True),
                    "status": "live",
                    "time": time_elem.get_text(strip=True) if time_elem else "Live",
                    "source": "flashscore",
                })

                if score:
                    scores = score.get_text(strip=True).split(":")
                    if len(scores) == 2:
                        live_matches[-1]["home_score"] = int(scores[0])
                        live_matches[-1]["away_score"] = int(scores[1])

            except Exception as e:
                self.logger.debug(f"Live score parse error: {e}")

        return live_matches

    def health_check(self) -> bool:
        """Check FlashScore accessibility."""
        html = self._fetch_page(self.BASE_URL)
        return html is not None and "flashscore" in html.lower()


class BeSoccerScraper(BaseScraper):
    """BeSoccer scraper for fixtures, standings, stats."""

    BASE_URL = "https://www.besoccer.com"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from BeSoccer."""
        # BeSoccer uses different URL structure
        # Main fixtures page
        url = f"{self.BASE_URL}/livescores"
        html = self._fetch_page(url, wait_for=".match")
        if not html:
            return []

        soup = self._parse_with_soup(html)
        matches = []

        for match_elem in soup.select(".match"):
            try:
                home = match_elem.select_one(".team.local .name")
                away = match_elem.select_one(".team.visitor .name")
                score = match_elem.select_one(".result")
                time_elem = match_elem.select_one(".time")

                if not home or not away:
                    continue

                matches.append({
                    "id": f"besoccer_{home.get_text(strip=True)}_{away.get_text(strip=True)}",
                    "home_team": home.get_text(strip=True),
                    "away_team": away.get_text(strip=True),
                    "date": date.today().strftime("%Y-%m-%d"),
                    "time": time_elem.get_text(strip=True) if time_elem else None,
                    "status": "finished" if score else "scheduled",
                    "source": "besoccer",
                })

                if score:
                    scores = score.get_text(strip=True).split("-")
                    if len(scores) == 2:
                        matches[-1]["home_score"] = int(scores[0])
                        matches[-1]["away_score"] = int(scores[1])

            except Exception as e:
                self.logger.debug(f"BeSoccer parse error: {e}")

        return matches

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        """BeSoccer odds require specific match page."""
        return []

    def get_standings(
        self,
        league_id: str,
        season_id: Optional[int] = None
    ) -> List[Dict]:
        """Get standings from BeSoccer."""
        # BeSoccer standings pages are competition-specific
        return []

    def get_livescores(self) -> List[Dict]:
        """Get live scores from BeSoccer."""
        return self.get_fixtures()

    def health_check(self) -> bool:
        html = self._fetch_page(self.BASE_URL)
        return html is not None


class MatchEnDirectScraper(BaseScraper):
    """MatchEnDirect.fr scraper for French fixtures and live scores."""

    BASE_URL = "https://www.matchendirect.fr"

    def __init__(self, config: ProviderConfig):
        super().__init__(config)

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures from MatchEnDirect."""
        url = f"{self.BASE_URL}/calendrier"
        html = self._fetch_page(url, wait_for=".match")
        if not html:
            return []

        soup = self._parse_with_soup(html)
        matches = []

        for match_elem in soup.select(".match, .rencontre"):
            try:
                home = match_elem.select_one(".equipe.domicile, .home")
                away = match_elem.select_one(".equipe.exterieur, .away")
                score = match_elem.select_one(".score, .resultat")
                time_elem = match_elem.select_one(".heure, .time")

                if not home or not away:
                    continue

                matches.append({
                    "id": f"matchendirect_{home.get_text(strip=True)}_{away.get_text(strip=True)}",
                    "home_team": home.get_text(strip=True),
                    "away_team": away.get_text(strip=True),
                    "date": date.today().strftime("%Y-%m-%d"),
                    "time": time_elem.get_text(strip=True) if time_elem else None,
                    "status": "finished" if score else "scheduled",
                    "source": "matchendirect",
                })

                if score:
                    scores = score.get_text(strip=True).replace(" ", "").split("-")
                    if len(scores) == 2:
                        matches[-1]["home_score"] = int(scores[0])
                        matches[-1]["away_score"] = int(scores[1])

            except Exception as e:
                self.logger.debug(f"MatchEnDirect parse error: {e}")

        return matches

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[str] = None
    ) -> List[Dict]:
        return []

    def get_standings(
        self,
        league_id: str,
        season_id: Optional[int] = None
    ) -> List[Dict]:
        return []

    def get_livescores(self) -> List[Dict]:
        url = f"{self.BASE_URL}/live"
        html = self._fetch_page(url, wait_for=".match")
        if not html:
            return []

        soup = self._parse_with_soup(html)
        return self._parse_live_matches(soup)

    def _parse_live_matches(self, soup: BeautifulSoup) -> List[Dict]:
        matches = []
        for match_elem in soup.select(".match.live, .rencontre.en-cours"):
            try:
                home = match_elem.select_one(".equipe.domicile")
                away = match_elem.select_one(".equipe.exterieur")
                score = match_elem.select_one(".score")

                if not home or not away:
                    continue

                matches.append({
                    "home_team": home.get_text(strip=True),
                    "away_team": away.get_text(strip=True),
                    "status": "live",
                    "source": "matchendirect",
                })

                if score:
                    scores = score.get_text(strip=True).replace(" ", "").split("-")
                    if len(scores) == 2:
                        matches[-1]["home_score"] = int(scores[0])
                        matches[-1]["away_score"] = int(scores[1])

            except Exception as e:
                self.logger.debug(f"MatchEnDirect live parse error: {e}")

        return matches

    def health_check(self) -> bool:
        html = self._fetch_page(self.BASE_URL)
        return html is not None