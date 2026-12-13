"""
Unified Client - Orchestrates all 20+ football data providers
Provides a single interface for fixtures, odds, standings, and statistics.
"""

import json
import logging
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from dataclasses import dataclass, field
from collections import defaultdict

from .base_provider import (
    BaseProvider,
    ProviderConfig,
    ProviderType,
    ProviderStatus,
    ProviderRegistry,
    ProviderResponse,
)

logger = logging.getLogger(__name__)


@dataclass
class UnifiedMatch:
    """Standardized match representation across all providers."""
    id: str
    home_team: str
    away_team: str
    date: str
    time: Optional[str] = None
    league: str = ""
    league_id: Optional[int] = None
    season_id: Optional[int] = None
    competition_type: str = "league"
    status: str = "scheduled"  # scheduled, live, finished, postponed
    home_score: Optional[int] = None
    away_score: Optional[int] = None
    source: str = ""
    provider_data: Dict = field(default_factory=dict)


@dataclass
class UnifiedOdds:
    """Standardized odds representation."""
    fixture_id: str
    provider: str
    home_odds: Optional[float] = None
    draw_odds: Optional[float] = None
    away_odds: Optional[float] = None
    over_2_5: Optional[float] = None
    under_2_5: Optional[float] = None
    btts_yes: Optional[float] = None
    btts_no: Optional[float] = None
    correct_score: Dict[str, float] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)
    market: str = "match_winner"  # match_winner, totals, btts, correct_score


@dataclass
class UnifiedStanding:
    """Standardized league standing."""
    league_id: int
    team_id: int
    team_name: str
    position: int
    played: int
    won: int
    drawn: int
    lost: int
    goals_for: int
    goals_against: int
    points: int
    provider: str
    season_id: Optional[int] = None


class UnifiedClient:
    """
    Unified client orchestrating all football data providers.
    Handles provider selection, fallback, aggregation, and caching.
    """

    # Standardized league mappings across providers
    LEAGUE_MAPPINGS = {
        "premier_league": {
            "sportmonks": 8,
            "football_data_org": 2021,
            "the_odds_api": "soccer_epl",
            "flashscore": "england/premier-league",
            "sofascore": 17,
            "betclic": "angl-premier-league-c3",
            "winamax": 2,
            "unibet": "premier-league",
            "pinnacle": 2,
            "betfair_exchange": 1,
            "oddsportal": "england/premier-league",
            "oddschecker": "football/english/premier-league",
            "smarket": "1.1",
        },
        "la_liga": {
            "sportmonks": 564,
            "football_data_org": 2014,
            "the_odds_api": "soccer_spain_la_liga",
            "flashscore": "spain/laliga",
            "sofascore": 8,
            "betclic": "espagne-laliga-c7",
            "winamax": 3,
            "unibet": "la-liga",
            "pinnacle": 3,
            "betfair_exchange": 2,
            "oddsportal": "spain/la-liga",
            "oddschecker": "football/spain/la-liga",
            "smarket": "1.2",
        },
        "bundesliga": {
            "sportmonks": 82,
            "football_data_org": 2002,
            "the_odds_api": "soccer_germany_bundesliga",
            "flashscore": "germany/bundesliga",
            "sofascore": 35,
            "betclic": "allemagne-bundesliga-c5",
            "winamax": 4,
            "unibet": "bundesliga",
            "pinnacle": 4,
            "betfair_exchange": 3,
            "oddsportal": "germany/bundesliga",
            "oddschecker": "football/germany/bundesliga",
            "smarket": "1.3",
        },
        "serie_a": {
            "sportmonks": 384,
            "football_data_org": 2019,
            "the_odds_api": "soccer_italy_serie_a",
            "flashscore": "italy/serie-a",
            "sofascore": 23,
            "betclic": "italie-serie-a-c6",
            "winamax": 5,
            "unibet": "serie-a",
            "pinnacle": 5,
            "betfair_exchange": 4,
            "oddsportal": "italy/serie-a",
            "oddschecker": "football/italy/serie-a",
            "smarket": "1.4",
        },
        "ligue_1": {
            "sportmonks": 301,
            "football_data_org": 2015,
            "the_odds_api": "soccer_france_ligue_one",
            "flashscore": "france/ligue-1",
            "sofascore": 34,
            "pmu": "ligue-1",
            "betclic": "ligue-1-mcdonald-s-c4",
            "winamax": 6,
            "unibet": "ligue-1",
            "pinnacle": 6,
            "betfair_exchange": 5,
            "oddsportal": "france/ligue-1",
            "oddschecker": "football/france/ligue-1",
            "smarket": "1.5",
        },
        "eredivisie": {
            "sportmonks": 203,
            "football_data_org": 2003,
            "the_odds_api": "soccer_netherlands_eredivisie",
            "flashscore": "netherlands/eredivisie",
            "sofascore": 37,
            "winamax": 7,
            "unibet": "eredivisie",
            "pinnacle": 7,
            "betfair_exchange": 6,
            "oddsportal": "netherlands/eredivisie",
            "oddschecker": "football/netherlands/eredivisie",
            "smarket": "1.6",
        },
        "primeira_liga": {
            "sportmonks": 462,
            "football_data_org": 2017,
            "the_odds_api": "soccer_portugal_primeira_liga",
            "flashscore": "portugal/primeira-liga",
            "sofascore": 42,
            "winamax": 8,
            "unibet": "primeira-liga",
            "pinnacle": 8,
            "betfair_exchange": 7,
            "oddsportal": "portugal/primeira-liga",
            "oddschecker": "football/portugal/primeira-liga",
            "smarket": "1.7",
        },
        "championship": {
            "sportmonks": 488,
            "football_data_org": 2016,
            "the_odds_api": "soccer_efl_champ",
            "flashscore": "england/championship",
            "sofascore": 18,
            "winamax": 9,
            "unibet": "championship",
            "pinnacle": 9,
            "betfair_exchange": 8,
            "oddsportal": "england/championship",
            "oddschecker": "football/english/championship",
            "smarket": "1.8",
        },
    }

    def __init__(
        self,
        providers: Optional[List[BaseProvider]] = None,
        cache_dir: Optional[Path] = None,
        default_provider_priority: Optional[List[str]] = None
    ):
        self.providers: Dict[str, BaseProvider] = {}
        self.cache_dir = cache_dir or Path(__file__).parent / "cache" / "unified"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # Default provider priority for each data type
        self.provider_priority = default_provider_priority or {
            "fixtures": ["sportmonks", "football_data_org", "the_odds_api", "flashscore", "sofascore", "betclic", "winamax", "unibet"],
            "odds": ["the_odds_api", "pinnacle", "betfair_exchange", "pmu", "betclic", "winamax", "unibet", "oddsportal", "oddschecker", "smarket", "sportmonks", "flashscore"],
            "standings": ["sportmonks", "football_data_org", "sofascore", "flashscore", "winamax", "unibet"],
            "team_stats": ["sportmonks", "sofascore", "winamax"],
            "h2h": ["sportmonks", "flashscore", "sofascore", "winamax", "unibet"],
            "livescores": ["flashscore", "sofascore", "sportmonks", "winamax", "unibet"],
        }

        # Register provided providers
        if providers:
            for provider in providers:
                self.register_provider(provider)

        # Setup logging
        self.logger = logging.getLogger("unified_client")
        self.logger.setLevel(logging.INFO)

        # Auto-register SofaScoreProvider (no API key needed - public API)
        # Only if Selenium is available
        try:
            from .sofascore_provider import SofaScoreProvider
            sofascore_config = ProviderConfig(
                name="sofascore",
                provider_type=ProviderType.REST_API,
                base_url="https://api.sofascore.com/api/v1/",
                rate_limit=2.0,  # 120/min - generous public API
                priority=7
            )
            provider = SofaScoreProvider(sofascore_config)
            self.register_provider(provider)
        except Exception as e:
            self.logger.warning(f"Could not register SofaScoreProvider: {e}")

        # Auto-register BetclicClient (no API key needed - public scraper)
        try:
            from .bookmakers import BetclicClient
            betclic_config = ProviderConfig(
                name="betclic",
                provider_type=ProviderType.WEB_SCRAPER,
                base_url="https://www.betclic.fr",
                rate_limit=0.5,  # Conservative rate limit for scraping
                priority=5
            )
            self.register_provider(BetclicClient(betclic_config))
        except Exception as e:
            self.logger.warning(f"Could not register BetclicClient: {e}")

        # Auto-register WinamaxClient (no API key needed - public API)
        try:
            from .bookmakers import WinamaxClient
            winamax_config = ProviderConfig(
                name="winamax",
                provider_type=ProviderType.REST_API,
                base_url="https://api.winamax.fr",
                rate_limit=2.0,
                priority=4
            )
            self.register_provider(WinamaxClient(winamax_config))
        except Exception as e:
            self.logger.warning(f"Could not register WinamaxClient: {e}")

        # Auto-register UnibetClient (no API key needed - public scraper)
        try:
            from .bookmakers import UnibetClient
            unibet_config = ProviderConfig(
                name="unibet",
                provider_type=ProviderType.WEB_SCRAPER,
                base_url="https://www.unibet.fr",
                rate_limit=0.5,
                priority=4
            )
            self.register_provider(UnibetClient(unibet_config))
        except Exception as e:
            self.logger.warning(f"Could not register UnibetClient: {e}")

        # Auto-register PinnacleClient (API requires institutional key)
        try:
            from .bookmakers import PinnacleClient
            pinnacle_config = ProviderConfig(
                name="pinnacle",
                provider_type=ProviderType.EXCHANGE,
                base_url="https://api.pinnacle.com",
                rate_limit=1.0,
                priority=3
            )
            self.register_provider(PinnacleClient(pinnacle_config))
        except Exception as e:
            self.logger.warning(f"Could not register PinnacleClient: {e}")

        # Auto-register BetfairExchangeClient (API requires app key + login)
        try:
            from .aggregators import BetfairExchangeClient
            betfair_config = ProviderConfig(
                name="betfair_exchange",
                provider_type=ProviderType.EXCHANGE,
                base_url="https://api.betfair.com/exchange/betting/json-rpc/v1",
                rate_limit=2.0,
                priority=3
            )
            self.register_provider(BetfairExchangeClient(betfair_config))
        except Exception as e:
            self.logger.warning(f"Could not register BetfairExchangeClient: {e}")
        self.register_provider(BetfairExchangeClient(betfair_config))

        # Auto-register OddsPortalScraper (requires Selenium)
        from .aggregators import OddsPortalScraper
        oddsportal_config = ProviderConfig(
            name="oddsportal",
            provider_type=ProviderType.WEB_SCRAPER,
            base_url="https://www.oddsportal.com",
            rate_limit=1.0,
            priority=2
        )
        self.register_provider(OddsPortalScraper(oddsportal_config))

        # Auto-register OddsCheckerScraper (requires Selenium)
        from .aggregators import OddsCheckerScraper
        oddschecker_config = ProviderConfig(
            name="oddschecker",
            provider_type=ProviderType.WEB_SCRAPER,
            base_url="https://www.oddschecker.com",
            rate_limit=1.0,
            priority=2
        )
        self.register_provider(OddsCheckerScraper(oddschecker_config))

        # Auto-register SmarketClient (API REST)
        from .aggregators import SmarketClient
        smarket_config = ProviderConfig(
            name="smarket",
            provider_type=ProviderType.EXCHANGE,
            base_url="https://api.smarkets.com/v3",
            rate_limit=5.0,
            priority=1
        )
        self.register_provider(SmarketClient(smarket_config))

    def register_provider(self, provider: BaseProvider):
        """Register a provider."""
        self.providers[provider.name] = provider
        ProviderRegistry.register(provider)
        self.logger.info(f"Registered provider: {provider.name} ({provider.config.provider_type.value})")

    def get_provider(self, name: str) -> Optional[BaseProvider]:
        """Get provider by name."""
        return self.providers.get(name)

    def get_league_id(self, league_key: str, provider_name: str) -> Optional[int]:
        """Get provider-specific league ID."""
        if league_key in self.LEAGUE_MAPPINGS:
            return self.LEAGUE_MAPPINGS[league_key].get(provider_name)
        return None

    def _try_providers(
        self,
        method_name: str,
        priority_list: List[str],
        *args,
        **kwargs
    ) -> List[Any]:
        """Try providers in priority order until one succeeds."""
        results = []
        errors = []

        for provider_name in priority_list:
            provider = self.get_provider(provider_name)
            if not provider or not provider.config.enabled:
                continue

            if not provider.health_check():
                self.logger.warning(f"Provider {provider_name} unhealthy, skipping")
                continue

            try:
                method = getattr(provider, method_name)
                result = method(*args, **kwargs)

                if result:
                    results.extend(result)
                    self.logger.info(f"Provider {provider_name} returned {len(result)} results")
                    break  # First successful provider wins
                else:
                    self.logger.info(f"Provider {provider_name} returned empty result")

            except Exception as e:
                errors.append(f"{provider_name}: {e}")
                self.logger.error(f"Provider {provider_name} error: {e}")

        if not results:
            self.logger.warning(f"All providers failed for {method_name}: {errors}")

        return results

    # =========================================================================
    # FIXTURES
    # =========================================================================

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_keys: Optional[List[str]] = None,
        days_ahead: int = 7
    ) -> List[UnifiedMatch]:
        """Get fixtures from best available provider."""
        if date_from is None:
            date_from = date.today().strftime("%Y-%m-%d")
        if date_to is None:
            date_to = (date.today() + timedelta(days=days_ahead)).strftime("%Y-%m-%d")

        priority = self.provider_priority.get("fixtures", [])
        all_matches = []

        for provider_name in priority:
            provider = self.get_provider(provider_name)
            if not provider or not provider.config.enabled:
                continue

            if not provider.health_check():
                continue

            try:
                # Get league IDs for this provider
                league_ids = None
                if league_keys:
                    league_ids = [self.get_league_id(key, provider_name) for key in league_keys]
                    league_ids = [lid for lid in league_ids if lid]

                matches = provider.get_fixtures(
                    date_from=date_from,
                    date_to=date_to,
                    league_ids=league_ids
                )

                if matches:
                    unified = self._standardize_fixtures(matches, provider_name)
                    all_matches.extend(unified)
                    self.logger.info(f"Fixtures from {provider_name}: {len(unified)} matches")
                    break

            except Exception as e:
                self.logger.error(f"Fixtures error from {provider_name}: {e}")

        return self._deduplicate_matches(all_matches)

    def get_fixtures_by_date(self, date_str: str, league_keys: Optional[List[str]] = None) -> List[UnifiedMatch]:
        """Get fixtures for a specific date."""
        return self.get_fixtures(date_from=date_str, date_to=date_str, league_keys=league_keys)

    def get_todays_matches(self, league_keys: Optional[List[str]] = None) -> List[UnifiedMatch]:
        """Get today's matches."""
        return self.get_fixtures_by_date(date.today().strftime("%Y-%m-%d"), league_keys)

    def get_tomorrows_matches(self, league_keys: Optional[List[str]] = None) -> List[UnifiedMatch]:
        """Get tomorrow's matches."""
        return self.get_fixtures_by_date(
            (date.today() + timedelta(days=1)).strftime("%Y-%m-%d"),
            league_keys
        )

    def _standardize_fixtures(self, raw_matches: List[Dict], provider: str) -> List[UnifiedMatch]:
        """Convert provider-specific fixture format to unified format."""
        unified = []
        for match in raw_matches:
            try:
                # This is a template - each provider implementation will override
                unified_match = UnifiedMatch(
                    id=f"{provider}_{match.get('id', 'unknown')}",
                    home_team=match.get("home_team", ""),
                    away_team=match.get("away_team", ""),
                    date=match.get("date", date.today().strftime("%Y-%m-%d")),
                    time=match.get("time"),
                    league=match.get("league", ""),
                    league_id=match.get("league_id"),
                    season_id=match.get("season_id"),
                    competition_type=match.get("competition_type", "league"),
                    status=match.get("status", "scheduled"),
                    home_score=match.get("home_score"),
                    away_score=match.get("away_score"),
                    source=provider,
                    provider_data=match
                )
                unified.append(unified_match)
            except Exception as e:
                self.logger.error(f"Error standardizing match from {provider}: {e}")
        return unified

    def _deduplicate_matches(self, matches: List[UnifiedMatch]) -> List[UnifiedMatch]:
        """Remove duplicate matches across providers."""
        seen = set()
        unique = []
        for match in matches:
            key = (
                match.home_team.lower().strip(),
                match.away_team.lower().strip(),
                match.date
            )
            if key not in seen:
                seen.add(key)
                unique.append(match)
        return unique

    # =========================================================================
    # ODDS
    # =========================================================================

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_keys: Optional[List[str]] = None,
        date: Optional[str] = None
    ) -> List[UnifiedOdds]:
        """Get odds from best available provider with fallback."""
        priority = self.provider_priority.get("odds", [])
        all_odds = []

        for provider_name in priority:
            provider = self.get_provider(provider_name)
            if not provider or not provider.config.enabled:
                continue

            if not provider.health_check():
                continue

            try:
                league_ids = None
                if league_keys:
                    league_ids = [self.get_league_id(key, provider_name) for key in league_keys]
                    league_ids = [lid for lid in league_ids if lid]

                odds = provider.get_odds(
                    fixture_id=fixture_id,
                    home_team=home_team,
                    away_team=away_team,
                    league_id=league_ids[0] if league_ids else None
                )

                if odds:
                    unified = self._standardize_odds(odds, provider_name)
                    all_odds.extend(unified)
                    self.logger.info(f"Odds from {provider_name}: {len(unified)} records")
                    break

            except Exception as e:
                self.logger.error(f"Odds error from {provider_name}: {e}")

        return all_odds

    def get_best_odds(self, home_team: str, away_team: str, date: Optional[str] = None) -> Dict[str, float]:
        """Get best odds across all providers for a match."""
        all_odds = self.get_odds(home_team=home_team, away_team=away_team)

        if not all_odds:
            return {}

        best = {
            "home": 0.0,
            "draw": 0.0,
            "away": 0.0,
            "over_2_5": 0.0,
            "under_2_5": 0.0,
        }
        sources = {}

        for odds in all_odds:
            if odds.home_odds and odds.home_odds > best["home"]:
                best["home"] = odds.home_odds
                sources["home"] = odds.provider
            if odds.draw_odds and odds.draw_odds > best["draw"]:
                best["draw"] = odds.draw_odds
                sources["draw"] = odds.provider
            if odds.away_odds and odds.away_odds > best["away"]:
                best["away"] = odds.away_odds
                sources["away"] = odds.provider
            if odds.over_2_5 and odds.over_2_5 > best["over_2_5"]:
                best["over_2_5"] = odds.over_2_5
                sources["over_2_5"] = odds.provider
            if odds.under_2_5 and odds.under_2_5 > best["under_2_5"]:
                best["under_2_5"] = odds.under_2_5
                sources["under_2_5"] = odds.provider

        return {"best_odds": best, "sources": sources}

    def _standardize_odds(self, raw_odds: List[Dict], provider: str) -> List[UnifiedOdds]:
        """Convert provider-specific odds to unified format."""
        unified = []
        for odd in raw_odds:
            try:
                unified_odd = UnifiedOdds(
                    fixture_id=str(odd.get("fixture_id", "")),
                    provider=provider,
                    home_odds=odd.get("home_odds") or odd.get("1"),
                    draw_odds=odd.get("draw_odds") or odd.get("X"),
                    away_odds=odd.get("away_odds") or odd.get("2"),
                    over_2_5=odd.get("over_2_5") or odd.get("over_2_5_goals"),
                    under_2_5=odd.get("under_2_5") or odd.get("under_2_5_goals"),
                    btts_yes=odd.get("btts_yes") or odd.get("btts"),
                    btts_no=odd.get("btts_no"),
                    correct_score=odd.get("correct_score", {}),
                    timestamp=datetime.now(),
                    market=odd.get("market", "match_winner")
                )
                unified.append(unified_odd)
            except Exception as e:
                self.logger.error(f"Error standardizing odds from {provider}: {e}")
        return unified

    # =========================================================================
    # STANDINGS
    # =========================================================================

    def get_standings(
        self,
        league_key: str,
        season_id: Optional[int] = None
    ) -> List[UnifiedStanding]:
        """Get standings from best available provider."""
        priority = self.provider_priority.get("standings", [])

        for provider_name in priority:
            provider = self.get_provider(provider_name)
            if not provider or not provider.config.enabled:
                continue

            if not provider.health_check():
                continue

            try:
                league_id = self.get_league_id(league_key, provider_name)
                if not league_id:
                    continue

                standings = provider.get_standings(league_id=league_id, season_id=season_id)
                if standings:
                    unified = self._standardize_standings(standings, provider_name, league_id, season_id)
                    self.logger.info(f"Standings from {provider_name}: {len(unified)} teams")
                    return unified

            except Exception as e:
                self.logger.error(f"Standings error from {provider_name}: {e}")

        return []

    def _standardize_standings(
        self,
        raw_standings: List[Dict],
        provider: str,
        league_id: int,
        season_id: Optional[int]
    ) -> List[UnifiedStanding]:
        """Convert provider-specific standings to unified format."""
        unified = []
        for standing in raw_standings:
            try:
                unified_standing = UnifiedStanding(
                    league_id=league_id,
                    team_id=standing.get("team_id", 0),
                    team_name=standing.get("team_name", ""),
                    position=standing.get("position", 0),
                    played=standing.get("played", 0),
                    won=standing.get("won", 0),
                    drawn=standing.get("drawn", 0),
                    lost=standing.get("lost", 0),
                    goals_for=standing.get("goals_for", 0),
                    goals_against=standing.get("goals_against", 0),
                    points=standing.get("points", 0),
                    provider=provider,
                    season_id=season_id
                )
                unified.append(unified_standing)
            except Exception as e:
                self.logger.error(f"Error standardizing standing from {provider}: {e}")
        return unified

    # =========================================================================
    # TEAM STATS & H2H
    # =========================================================================

    def get_team_stats(self, team_name: str, league_key: str, season_id: Optional[int] = None) -> Dict:
        """Get team stats from available providers."""
        priority = self.provider_priority.get("team_stats", [])

        for provider_name in priority:
            provider = self.get_provider(provider_name)
            if not provider or not provider.config.enabled:
                continue

            if not provider.health_check():
                continue

            try:
                team_id = self._find_team_id(provider, team_name, league_key)
                if not team_id:
                    continue

                stats = provider.get_team_stats(team_id=team_id, season_id=season_id)
                if stats:
                    return stats
            except Exception as e:
                self.logger.error(f"Team stats error from {provider_name}: {e}")

        return {}

    def get_h2h(self, home_team: str, away_team: str, league_key: str) -> List[Dict]:
        """Get head-to-head matches."""
        priority = self.provider_priority.get("h2h", [])

        for provider_name in priority:
            provider = self.get_provider(provider_name)
            if not provider or not provider.config.enabled:
                continue

            if not provider.health_check():
                continue

            try:
                home_id = self._find_team_id(provider, home_team, league_key)
                away_id = self._find_team_id(provider, away_team, league_key)
                if not home_id or not away_id:
                    continue

                h2h = provider.get_h2h(team_id_1=home_id, team_id_2=away_id)
                if h2h:
                    self.logger.info(f"H2H from {provider_name}: {len(h2h)} matches")
                    return h2h
            except Exception as e:
                self.logger.error(f"H2H error from {provider_name}: {e}")

        return []

    def _find_team_id(self, provider: BaseProvider, team_name: str, league_key: str) -> Optional[int]:
        """Find team ID using provider's search."""
        try:
            if hasattr(provider, 'find_team_id'):
                league_id = self.get_league_id(league_key, provider.name)
                return provider.find_team_id(team_name, league_id)
        except Exception:
            pass
        return None

    # =========================================================================
    # LIVE SCORES
    # =========================================================================

    def get_livescores(self) -> List[UnifiedMatch]:
        """Get live scores from all providers."""
        priority = self.provider_priority.get("livescores", [])
        all_live = []

        for provider_name in priority:
            provider = self.get_provider(provider_name)
            if not provider or not provider.config.enabled:
                continue

            try:
                live = provider.get_livescores()
                if live:
                    unified = self._standardize_fixtures(live, provider_name)
                    all_live.extend(unified)
            except Exception as e:
                self.logger.error(f"Livescores error from {provider_name}: {e}")

        return self._deduplicate_matches(all_live)

    # =========================================================================
    # PROVIDER MANAGEMENT
    # =========================================================================

    def get_provider_status(self) -> Dict[str, Dict]:
        """Get status of all registered providers."""
        status = {}
        for name, provider in self.providers.items():
            status[name] = {
                "type": provider.config.provider_type.value,
                "status": provider.status.value,
                "enabled": provider.config.enabled,
                "priority": provider.config.priority,
                "last_error": provider._last_error,
                "request_count": provider._request_count,
            }
        return status

    def health_check_all(self) -> Dict[str, bool]:
        """Run health check on all providers."""
        return ProviderRegistry.health_check_all()

    def close(self):
        """Close all provider connections."""
        ProviderRegistry.close_all()
        self.providers.clear()


# Convenience function for quick setup
def create_unified_client(
    sportmonks_key: Optional[str] = None,
    odds_api_key: Optional[str] = None,
    football_data_key: Optional[str] = None,
    cache_dir: Optional[Path] = None,
    proxy_config: Optional[Dict[str, Any]] = None
) -> UnifiedClient:
    """Create unified client with common providers.

    Args:
        sportmonks_key: API key for Sportmonks (optional)
        odds_api_key: API key for TheOddsAPI (optional)
        football_data_key: API key for Football-Data.org (optional)
        cache_dir: Path for cache directory (optional)
        proxy_config: Dict with proxy configuration:
            - proxy_file: Path to file with proxies (one per line)
            - proxies: List of proxy URLs
            - env: Set environment variables PROXY_URL, PROXIES
    """
    client = UnifiedClient(cache_dir=cache_dir)

    # Import here to avoid circular imports
    from .sportmonks import SportmonksClient
    from .odds_api import TheOddsAPIClient
    from .football_data_org import FootballDataOrgClient

    # Optional: Configure proxy support for aggregators BEFORE importing aggregators
    # because the module initializes proxy manager at import time
    if proxy_config:
        # Set environment variables if provided in config (don't overwrite existing)
        if proxy_config.get('env'):
            if proxy_config.get('proxy_url'):
                os.environ['PROXY_URL'] = proxy_config.get('proxy_url')
            if proxy_config.get('proxies'):
                os.environ['PROXIES'] = proxy_config.get('proxies')
        if proxy_config.get('proxy_file'):
            from .aggregators import load_proxies_from_file
            load_proxies_from_file(proxy_config['proxy_file'])
        # Re-configure proxy manager from updated environment
        from .aggregators import configure_proxies_from_env
        configure_proxies_from_env()

    # Now import aggregators (after proxy config)
    from .aggregators import OddsPortalScraper, OddsCheckerScraper, SmarketClient

    if sportmonks_key:
        config = ProviderConfig(
            name="sportmonks",
            provider_type=ProviderType.REST_API,
            base_url="https://api.sportmonks.com/v3/football",
            api_key=sportmonks_key,
            rate_limit=1.0,  # 60/min
            priority=10
        )
        client.register_provider(SportmonksClient(config))

    if odds_api_key:
        config = ProviderConfig(
            name="the_odds_api",
            provider_type=ProviderType.REST_API,
            base_url="https://api.the-odds-api.com/v4",
            api_key=odds_api_key,
            rate_limit=10.0,  # higher limit
            priority=9
        )
        client.register_provider(TheOddsAPIClient(config))

    if football_data_key:
        config = ProviderConfig(
            name="football_data_org",
            provider_type=ProviderType.REST_API,
            base_url="https://api.football-data.org/v4",
            api_key=football_data_key,
            rate_limit=1.0,  # 10/min free tier
            priority=8
        )
        client.register_provider(FootballDataOrgClient(config))

    # Register OddsPortal and OddsChecker with proxy support
    # These are disabled by default but can be enabled when needed
    # (they have Cloudflare protection)
    oddsportal_config = ProviderConfig(
        name="oddsportal",
        provider_type=ProviderType.WEB_SCRAPER,
        base_url="https://www.oddsportal.com",
        rate_limit=1.0,
        priority=2
    )
    client.register_provider(OddsPortalScraper(oddsportal_config))

    oddschecker_config = ProviderConfig(
        name="oddschecker",
        provider_type=ProviderType.WEB_SCRAPER,
        base_url="https://www.oddschecker.com",
        rate_limit=1.0,
        priority=2
    )
    client.register_provider(OddsCheckerScraper(oddschecker_config))

    # Register Smarkets
    smarket_config = ProviderConfig(
        name="smarket",
        provider_type=ProviderType.EXCHANGE,
        base_url="https://api.smarkets.com/v3",
        rate_limit=5.0,
        priority=1
    )
    client.register_provider(SmarketClient(smarket_config))

    return client