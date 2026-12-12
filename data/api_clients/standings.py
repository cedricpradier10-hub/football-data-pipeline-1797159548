"""
StandingsClient - Classements actuels via open-matchday (résultats de la saison)
Calcule les standings à partir des résultats joués.
"""

import csv
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional


class StandingsClient:
    def __init__(self, open_matchday_dir: Optional[str] = None):
        if open_matchday_dir is None:
            self.data_dir = Path(__file__).resolve().parent.parent.parent / 'data' / 'raw' / 'open-matchday' / 'data'
        else:
            self.data_dir = Path(open_matchday_dir)
        self._standings_cache: Dict[str, Dict] = {}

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

    def get_standings(self, league_key: str) -> Dict[str, Dict]:
        """Retourne le classement actuel pour un championnat."""
        if league_key in self._standings_cache:
            return self._standings_cache[league_key]

        league_dir = self.data_dir / league_key
        if not league_dir.exists():
            return {}

        results = self._load_results(league_dir)

        # Calculer le classement
        stats = defaultdict(lambda: {
            'team': '',
            'played': 0, 'won': 0, 'drawn': 0, 'lost': 0,
            'gf': 0, 'ga': 0, 'gd': 0, 'points': 0,
        })

        for m in results:
            h = m.get('home', '') or m.get('HomeTeam', '')
            a = m.get('away', '') or m.get('AwayTeam', '')
            hs = m.get('home_score') or m.get('FTHG')
            ahs = m.get('away_score') or m.get('FTAG')
            result = m.get('result') or m.get('FTR')

            if not hs or not ahs:
                continue

            hs, ahs = int(hs), int(ahs)

            # Mise à jour équipe domicile
            stats[h]['team'] = h
            stats[h]['played'] += 1
            stats[h]['gf'] += hs
            stats[h]['ga'] += ahs
            if result == 'H':
                stats[h]['won'] += 1
                stats[h]['points'] += 3
            elif result == 'D':
                stats[h]['drawn'] += 1
                stats[h]['points'] += 1
            else:
                stats[h]['lost'] += 1

            # Mise à jour équipe extérieure
            stats[a]['team'] = a
            stats[a]['played'] += 1
            stats[a]['gf'] += ahs
            stats[a]['ga'] += hs
            if result == 'A':
                stats[a]['won'] += 1
                stats[a]['points'] += 3
            elif result == 'D':
                stats[a]['drawn'] += 1
                stats[a]['points'] += 1
            else:
                stats[a]['lost'] += 1

        # Calculer GD et trier
        for team_data in stats.values():
            team_data['gd'] = team_data['gf'] - team_data['ga']

        # Trier par points desc, GD desc, GF desc
        sorted_teams = sorted(
            stats.values(),
            key=lambda x: (x['points'], x['gd'], x['gf']),
            reverse=True
        )

        standings = {}
        for i, team in enumerate(sorted_teams, 1):
            team['position'] = i
            standings[team['team']] = team

        self._standings_cache[league_key] = standings
        return standings

    def get_team_position(self, team: str, league_key: str) -> Optional[int]:
        """Retourne la position d'une équipe au classement."""
        standings = self.get_standings(league_key)
        team_data = standings.get(team)
        return team_data['position'] if team_data else None

    def get_team_stats(self, team: str, league_key: str) -> Optional[Dict]:
        """Retourne les stats complètes d'une équipe."""
        standings = self.get_standings(league_key)
        return standings.get(team)