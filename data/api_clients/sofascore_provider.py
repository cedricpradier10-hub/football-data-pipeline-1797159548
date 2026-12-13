"""
SofaScore Provider - Wrapper for SofascoreClient to integrate with provider system.

The SofascoreClient class (sofascore.py) provides full API access to https://api.sofascore.com
but doesn't inherit from BaseProvider. This wrapper implements the BaseProvider interface
using SofascoreClient internally.

Enhanced with CloudflareBypassMixin for proxy support and Cloudflare bypass.
"""

import logging
from pathlib import Path
from typing import Dict, List, Optional

from .base_provider import BaseProvider, ProviderConfig, ProviderType, ProviderResponse, ProviderStatus
from .sofascore import SofascoreClient
from .aggregators import CloudflareBypassMixin

logger = logging.getLogger(__name__)


class SofaScoreProvider(CloudflareBypassMixin, BaseProvider):
    """Provider wrapping SofascoreClient for the unified pipeline."""

    def __init__(self, config: ProviderConfig, data_dir: Optional[str] = None):
        CloudflareBypassMixin.__init__(self, config)
        BaseProvider.__init__(self, config)
        # Add _use_selenium attribute expected by CloudflareBypassMixin
        self._use_selenium = getattr(config, 'use_selenium', False)
        self.client = SofascoreClient(data_dir=data_dir)
        self.client.set_parent_provider(self)

    # ---- Fixtures ----

    def get_fixtures(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        league_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """Get fixtures via SofaScore API."""
        try:
            # SofaScore doesn't support date filtering via API - get config first
            config = self.client.get_config()
            leagues = config.get("uniqueTournaments", [])

            # If specific league_ids requested, filter; otherwise return all
            if league_ids:
                leagues = [l for l in leagues if any(str(l.get("id")) in lid for lid in league_ids)]

            # Build fixture list from tournaments
            fixtures = []
            for k in leagues:
                league_id = k.get("id")
                if not league_id:
                    continue

                seasons = self.client.get_seasons(int(league_id))
                if not seasons:
                    continue

                for season in seasons:
                    season_id = season.get("id")
                    if not season_id:
                        continue

                    matches = self.client.get_matches_by_date(
                        int(league_id), int(season_id), date_from or "2020-01-01", date_to or "2025-12-31"
                    )

                    for m in matches:
                        fixtures.append({
                            "id": f"sofascore_{m.get('game_id', '')}",
                            "home_team": m.get("home_team", ""),
                            "away_team": m.get("away_team", ""),
                            "date": m.get("date", ""),
                            "time": m.get("time"),
                            "league": k.get("name", ""),
                            "league_id": league_id,
                            "season_id": season_id,
                            "status": m.get("status", "scheduled"),
                            "source": "sofascore",
                        })

            return fixtures
        except Exception as e:
            logger.error(f"SofaScore fixtures error: {e}")
            return []

    # ---- Odds ----

    def get_odds(
        self,
        fixture_id: Optional[str] = None,
        home_team: Optional[str] = None,
        away_team: Optional[str] = None,
        league_id: Optional[int] = None
    ) -> List[Dict]:
        """SofaScore doesn't provide odds via public API - return empty."""
        logger.debug("SofaScore odds not available via public API")
        return []

    # ---- Standings ----

    def get_standings(
        self,
        league_id: int,
        season_id: Optional[int] = None
    ) -> List[Dict]:
        """Get standings via SofaScore API."""
        try:
            data = self.client.get_tournament_standings(league_id, season_id or 2024)
            if not data or "standings" not in data:
                return []

            rows = data["standings"][0].get("rows", [])
            if not rows:
                return []

            standings = []
            for row in rows:
                standings.append({
                    "position": row.get("position", 0),
                    "team_name": row.get("team", {}).get("name", ""),
                    "played": row.get("matches", 0),
                    "won": row.get("wins", 0),
                    "drawn": row.get("draws", 0),
                    "lost": row.get("losses", 0),
                    "goals_for": row.get("scoresFor", 0),
                    "goals_against": row.get("scoresAgainst", 0),
                    "goal_difference": row.get("goalDifference", 0),
                    "points": row.get("points", 0),
                    "league_id": league_id,
                    "season_id": season_id or 2024,
                    "source": "sofascore",
                })

            return standings
        except Exception as e:
            logger.error(f"SofaScore standings error: {e}")
            return []

    # ---- Team Stats ----

    def get_team_stats(self, team_id: int, season_id: Optional[int] = None) -> Dict:
        """SofaScore team stats - not fully implemented via public API."""
        return {}

    # ---- H2H ----

    def get_h2h(self, team_id_1: int, team_id_2: int) -> List[Dict]:
        """Head-to-head via SofaScore match retrieval."""
        try:
            # Get recent matches for both teams and find common ones
            # This is a simplified implementation
            return []
        except Exception as e:
            logger.error(f"SofaScore H2H error: {e}")
            return []

    # ---- Live Scores ----

    def get_livescores(self) -> List[Dict]:
        """Get live matches via SofaScore API."""
        try:
            matches = self.client.get_live_matches()
            result = []

            for event in matches:
                result.append({
                    "game_id": event.get("id"),
                    "home_team": event.get("home_team", ""),
                    "away_team": event.get("away_team", ""),
                    "status": event.get("status", ""),
                    "source": "sofascore",
                })

            return result
        except Exception as e:
            logger.error(f"SofaScore live scores error: {e}")
            return []

    # ---- Health Check ----

    def health_check(self) -> bool:
        """Check SofaScore API accessibility."""
        try:
            config = self.client.get_config()
            return bool(config.get("uniqueTournaments"))
        except Exception:
            return False