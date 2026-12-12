"""
H2HClient - Head-to-Head historique via open-matchday (résultats passés)
Fournit les stats H2H à partir des fichiers results_2627.csv.
"""

import csv
from pathlib import Path
from typing import Dict, List, Optional


class H2HClient:
    def __init__(self, open_matchday_dir: Optional[str] = None):
        if open_matchday_dir is None:
            self.data_dir = Path(__file__).resolve().parent.parent.parent / 'data' / 'raw' / 'open-matchday' / 'data'
        else:
            self.data_dir = Path(open_matchday_dir)
        self._h2h_cache: Dict[str, List[Dict]] = {}

    def _load_results(self, league_dir: Path) -> List[Dict]:
        """Charge les résultats d'un championnat."""
        results_file = league_dir / 'results_2627.csv'
        if not results_file.exists():
            return []
        matches = []
        try:
            with open(results_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    matches.append(row)
        except Exception:
            pass
        return matches

    def get_h2h(self, home_team: str, away_team: str, league_key: str, limit: int = 10) -> List[Dict]:
        """Retourne les derniers confrontations directes."""
        cache_key = f"{league_key}|{home_team}|{away_team}"
        if cache_key in self._h2h_cache:
            return self._h2h_cache[cache_key][:limit]

        league_dir = self.data_dir / league_key
        if not league_dir.exists():
            return []

        results = self._load_results(league_dir)
        h2h_matches = []

        for m in results:
            h = m.get('home', '') or m.get('HomeTeam', '')
            a = m.get('away', '') or m.get('AwayTeam', '')
            if (h == home_team and a == away_team) or (h == away_team and a == home_team):
                h2h_matches.append({
                    'date': m.get('date', ''),
                    'home_team': h,
                    'away_team': a,
                    'home_score': m.get('home_score') or m.get('FTHG'),
                    'away_score': m.get('away_score') or m.get('FTAG'),
                    'result': m.get('result') or m.get('FTR'),
                })

        # Trier par date décroissante
        h2h_matches.sort(key=lambda x: x['date'], reverse=True)
        self._h2h_cache[cache_key] = h2h_matches
        return h2h_matches[:limit]