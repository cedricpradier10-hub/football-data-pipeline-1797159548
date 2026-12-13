"""
Scrapers Only Client - Simplified client for getting live scores using web scrapers only.
This module provides a simple interface for scheduled tasks to get live sports scores.
"""

import json
import logging
from typing import List, Dict, Any

from .api_clients.unified_client import UnifiedClient

logger = logging.getLogger(__name__)


class ScrapersOnlyClient:
    """
    Client that uses only scraper-based providers for live scores.
    Filters out API-based providers that require authentication.
    """

    def __init__(self):
        # Create unified client
        self.client = UnifiedClient()

        # Keep only scraper providers that might have live scores
        self.scraper_names = ["betclic", "unibet", "oddsportal", "oddschecker", "sofascore"]

        for name, provider in self.client.providers.items():
            if name not in self.scraper_names:
                provider.config.enabled = False
            elif provider.config.provider_type.value not in ["web_scraper"] and name != "sofascore":
                # sofascore is REST_API but public
                provider.config.enabled = False

        # Update live scores priority to only use scrapers
        self.client.provider_priority["livescores"] = [
            p for p in self.client.provider_priority.get("livescores", [])
            if p in self.scraper_names
        ]

        logger.info(f"ScrapersOnlyClient initialized with providers: {self.scraper_names}")
        logger.info(f"Live scores priority: {self.client.provider_priority['livescores']}")

    def get_livescores(self) -> List[Dict[str, Any]]:
        """
        Get live scores from scraper-based providers only.
        Returns a list of match dictionaries with live score data.
        """
        try:
            # Use the unified client's get_livescores method
            unified_matches = self.client.get_livescores()

            # Convert UnifiedMatch objects to dicts
            results = []
            for match in unified_matches:
                match_dict = {
                    "id": match.id,
                    "home_team": match.home_team,
                    "away_team": match.away_team,
                    "date": match.date,
                    "time": match.time,
                    "league": match.league,
                    "league_id": match.league_id,
                    "season_id": match.season_id,
                    "competition_type": match.competition_type,
                    "status": match.status,
                    "home_score": match.home_score,
                    "away_score": match.away_score,
                    "source": match.source,
                    "provider_data": match.provider_data,
                }
                results.append(match_dict)

            logger.info(f"Retrieved {len(results)} live matches from scrapers")
            return results

        except Exception as e:
            logger.error(f"Error getting live scores: {e}")
            return []


def get_scrapers_only_client() -> ScrapersOnlyClient:
    """Factory function to create a ScrapersOnlyClient instance."""
    return ScrapersOnlyClient()


if __name__ == "__main__":
    # Allow running directly for testing
    import sys
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)

    client = get_scrapers_only_client()
    livescores = client.get_livescores()

    print(json.dumps(livescores, ensure_ascii=False, default=str))