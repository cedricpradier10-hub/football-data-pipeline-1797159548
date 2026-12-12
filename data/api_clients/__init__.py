"""
Unified Football Data Providers
Centralized data aggregation from 20+ sources for SPORT ONE prediction system.
"""

from .base_provider import (
    BaseProvider,
    ProviderConfig,
    ProviderType,
    ProviderStatus,
    ProviderResponse,
    ProviderRegistry,
)

from .unified_client import (
    UnifiedClient,
    UnifiedMatch,
    UnifiedOdds,
    UnifiedStanding,
    create_unified_client,
)

from .sportmonks import SportmonksClient
from .odds_api import TheOddsAPIClient
from .football_data_org import FootballDataOrgClient
from .scraper_base import (
    BaseScraper,
    FlashScoreScraper,
    BeSoccerScraper,
    MatchEnDirectScraper,
)
from .bookmakers import (
    BetclicClient,
    WinamaxClient,
    Bet365Client,
    UnibetClient,
    PinnacleClient,
)
from .aggregators import (
    OddsPortalScraper,
    OddsCheckerScraper,
    SmarketClient,
    BetfairExchangeClient,
)

__all__ = [
    # Base
    "BaseProvider",
    "ProviderConfig",
    "ProviderType",
    "ProviderStatus",
    "ProviderResponse",
    "ProviderRegistry",
    # Unified
    "UnifiedClient",
    "UnifiedMatch",
    "UnifiedOdds",
    "UnifiedStanding",
    "create_unified_client",
    # REST APIs
    "SportmonksClient",
    "TheOddsAPIClient",
    "FootballDataOrgClient",
    # Scrapers
    "BaseScraper",
    "FlashScoreScraper",
    "BeSoccerScraper",
    "MatchEnDirectScraper",
    # Bookmakers
    "BetclicClient",
    "WinamaxClient",
    "Bet365Client",
    "UnibetClient",
    "PinnacleClient",
    # Aggregators
    "OddsPortalScraper",
    "OddsCheckerScraper",
    "SmarketClient",
    "BetfairExchangeClient",
]
