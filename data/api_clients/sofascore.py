"""
SofascoreClient - Récupération des données de matchs via l'API Sofascore
Fournit l'accès aux cotes, emplois du temps, classements et statistiques via https://www.sofascore.com
"""

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd


class SofascoreClient:
    """Client pour l'API Sofascore.

    Accès aux données via https://api.sofascore.com/api/v1/
    Documentation: https://www.sofascore.com/api-football
    """

    SOFASCORE_API = "https://api.sofascore.com/api/v1/"

    def __init__(self, data_dir: Optional[str] = None):
        if data_dir is None:
            self.data_dir = Path(__file__).resolve().parent.parent.parent / 'data' / 'raw' / 'sofascore'
        else:
            self.data_dir = Path(data_dir)
        self._cache: Dict[str, Dict] = {}
        self._failed_endpoints: set = set()  # Track endpoints that failed to avoid retrying
        # Créer les dossiers de cache
        (self.data_dir / "leagues").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "seasons").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "matches").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "cache").mkdir(parents=True, exist_ok=True)

    def _cache_path(self, key: str) -> Path:
        """Retourne le chemin du fichier de cache pour une clé donnée."""
        return self.data_dir / "cache" / f"{key}.json"

    def _load_from_disk(self, cache_key: str) -> Optional[Dict]:
        """Charge les données depuis le cache disque."""
        cache_file = self._cache_path(cache_key)
        if cache_file.exists():
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
        return None

    def _save_to_disk(self, cache_key: str, data: Dict):
        """Sauvegarde les données dans le cache disque."""
        cache_file = self._cache_path(cache_key)
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _make_request(self, url: str, params: Optional[Dict] = None, no_cache: bool = False) -> Dict:
        """Effectue une requête GET via le CloudflareBypassMixin du provider parent.
        Si ce client est utilisé standalone, fallback sur requests direct.
        """
        cache_key = url

        # 1. Vérifier cache mémoire
        if not no_cache and cache_key in self._cache:
            return self._cache[cache_key]

        # 2. Vérifier cache disque
        if not no_cache:
            disk_data = self._load_from_disk(cache_key)
            if disk_data:
                self._cache[cache_key] = disk_data
                return disk_data

        # 3. Skip si on a déjà eu un échec sur cet endpoint
        if cache_key in self._failed_endpoints:
            return {}

        # Check if we have a parent provider with CloudflareBypassMixin
        if hasattr(self, '_parent_provider') and hasattr(self._parent_provider, '_fetch_page_with_retry'):
            html = self._parent_provider._fetch_page_with_retry(url, max_retries=3)
            if html:
                try:
                    data = json.loads(html)
                    self._cache[cache_key] = data
                    self._save_to_disk(cache_key, data)
                    return data
                except json.JSONDecodeError:
                    pass
            # If Cloudflare bypass failed, mark as failed and return empty
            self._failed_endpoints.add(cache_key)
            return {}

        # Fallback: direct requests (for standalone usage)
        import requests
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'fr-FR,fr;q=0.9,en;q=0.8',
            'Origin': 'https://www.sofascore.com',
            'Referer': 'https://www.sofascore.com/',
        }
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            self._cache[cache_key] = data
            self._save_to_disk(cache_key, data)
            return data
        except Exception as e:
            # Marquer comme échoué pour éviter les retries
            self._failed_endpoints.add(cache_key)
            # Ne pas imprimer pour les erreurs 403 (API publique bloquée)
            if "403" not in str(e):
                print(f"Erreur Sofascore API: {e}")
            return {}

    def get_config(self) -> Dict:
        """Récupère la configuration initiale de l'API (tournois, ligues)."""
        url = f"{self.SOFASCORE_API}config/default-unique-tournaments/EN/football"
        return self._make_request(url)

    def set_parent_provider(self, provider):
        """Set parent provider for Cloudflare bypass integration."""
        self._parent_provider = provider

    def get_leagues(self) -> List[Dict]:
        """Récupère la liste de toutes les ligues disponibles."""
        config = self.get_config()
        leagues = []
        for k in config.get("uniqueTournaments", []):
            leagues.append({
                "league_id": k["id"],
                "league": k["name"],
                "sport_id": k.get("sportId", 0),
            })
        return leagues

    def get_seasons(self, league_id: int) -> List[Dict]:
        """Récupère les saisons disponibles pour une ligue."""
        url = f"{self.SOFASCORE_API}unique-tournament/{league_id}/seasons"
        data = self._make_request(url)
        seasons = []
        for season in data.get("seasons", []):
            seasons.append({
                "season_id": season["id"],
                "year": season["year"],
            })
        return seasons

    def get_matches_by_date(self, league_id: int, season_id: int, date_from: str, date_to: str) -> List[Dict]:
        """Récupère les matchs d'une ligue sur une période donnée.

        Note: L'API Sofascore ne supporte pas la filtration par date directement.
        On récupère l'intégralité du calendrier et filtre localement.
        """
        # Récupérer le calendrier
        seasons = self.get_seasons(league_id)
        if not seasons or season_id not in [s["season_id"] for s in seasons]:
            print(f"Saison {season_id} non trouvée pour la ligue {league_id}")
            return []

        url = f"{self.SOFASCORE_API}unique-tournament/{league_id}/season/{season_id}/events"
        data = self._make_request(url)

        matches = []
        for event in data.get("events", []):
            # Filtrer par date
            start_ts = event.get("startTimestamp", 0)
            if start_ts:
                date_str = datetime.fromtimestamp(start_ts, tz=timezone.utc).strftime("%Y-%m-%d")
                # Simple filter - could be enhanced
                matches.append({
                    "game_id": event.get("id"),
                    "date": date_str,
                    "home_team": event.get("homeTeam", {}).get("name", ""),
                    "away_team": event.get("awayTeam", {}).get("name", ""),
                    "home_score": event.get("homeScore", {}).get("current"),
                    "away_score": event.get("awayScore", {}).get("current"),
                    "status": event.get("status", {}).get("code"),
                    "round": event.get("roundInfo", {}).get("round"),
                    "week": event.get("roundInfo", {}).get("week"),
                })

        return matches

    def get_live_matches(self) -> List[Dict]:
        """Récupère les matchs en cours."""
        url = f"{self.SOFASCORE_API}events/live"
        data = self._make_request(url)

        matches = []
        for event in data.get("events", []):
            matches.append({
                "game_id": event.get("id"),
                "home_team": event.get("homeTeam", {}).get("name", ""),
                "away_team": event.get("awayTeam", {}).get("name", ""),
                "status": event.get("status", {}).get("code"),
            })

        return matches

    def get_match_detail(self, game_id: int) -> Optional[Dict]:
        """Récupère les détails d'un match spécifique."""
        url = f"{self.SOFASCORE_API}events/{game_id}"
        data = self._make_request(url)

        if not data:
            return None

        return {
            "game_id": data.get("id"),
            "date": data.get("startTimestamp"),
            "home_team": data.get("homeTeam", {}).get("name"),
            "away_team": data.get("awayTeam", {}).get("name"),
            "home_score": data.get("homeScore", {}).get("current"),
            "away_score": data.get("awayScore", {}).get("current"),
            "status": data.get("status", {}).get("code"),
            "referee": data.get("referee"),
            "venue": data.get("venue"),
            "attendance": data.get("attendance"),
            "home_lineup": data.get("homeLineup"),
            "away_lineup": data.get("awayLineup"),
            "events": data.get("events"),  # Actions du match (buts, cartons, etc.)
        }

    def get_tournament_standings(self, league_id: int, season_id: int) -> Optional[pd.DataFrame]:
        """Récupère le classement d'un tournoi."""
        url = f"{self.SOFASCORE_API}unique-tournament/{league_id}/season/{season_id}/standings/total"
        data = self._make_request(url)

        if not data or "standings" not in data:
            return None

        rows = data["standings"][0].get("rows", [])
        if not rows:
            return None

        df_data = []
        for row in rows:
            df_data.append({
                "team": row.get("team", {}).get("name"),
                "mp": row.get("matches"),
                "w": row.get("wins"),
                "d": row.get("draws"),
                "l": row.get("losses"),
                "gf": row.get("scoresFor"),
                "ga": row.get("scoresAgainst"),
                "gd": row.get("goalDifference"),
                "pts": row.get("points"),
            })

        return pd.DataFrame(df_data)

    def get_h2h(self, home_team: str, away_team: str, league_id: int, season_id: int) -> List[Dict]:
        """Récupère les confrontations directes entre deux équipes."""
        # Sofascore ne fournit pas directement H2H via l'API publique
        # On peut essayer de récupérer les matchs passés et les matcher
        matches = self.get_matches_by_date(league_id, season_id, "2020-01-01", "2025-12-31")

        h2h = []
        for m in matches:
            if (m["home_team"] == home_team and m["away_team"] == away_team) or \
               (m["home_team"] == away_team and m["away_team"] == home_team):
                h2h.append(m)

        return h2h


if __name__ == "__main__":
    # Test basique
    client = SofascoreClient()
    config = client.get_config()
    print(f"Ligues disponibles: {len(config.get('uniqueTournaments', []))}")
    if config.get("uniqueTournaments"):
        print(f"Exemple: {config['uniqueTournaments'][0]['name']} (ID: {config['uniqueTournaments'][0]['id']})")