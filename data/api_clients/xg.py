"""
XGClient - Récupération des expected goals via les fichiers open-matchday
Utilise les colonnes xG_home, xG_away des CSV résultats et fixtures.
Si non disponibles, calcule une estimation depuis les tirs/tirs cadrés.
"""

import csv
import re
import unicodedata
from pathlib import Path
from typing import Dict, Optional


class XGClient:
    def __init__(self, open_matchday_dir: Optional[str] = None):
        if open_matchday_dir is None:
            self.data_dir = Path(__file__).resolve().parent.parent.parent / 'data' / 'raw' / 'open-matchday' / 'data'
        else:
            self.data_dir = Path(open_matchday_dir)
        self._xg_cache: Dict[str, Dict] = {}

    @staticmethod
    def _normalize_team_name(name: str) -> str:
        """Normalize team name for fuzzy matching."""
        if not name:
            return ''
        name = unicodedata.normalize('NFD', name.lower().strip())
        name = ''.join(c for c in name if unicodedata.category(c) != 'Mn')
        # Remove common suffixes
        suffixes = ['fc', 'afc', 'cf', 'sc', 'ac', 'as', 'rc', 'rcs', 'united', 'town', 'rovers', 'wanderers', 'athletic', 'athletico']
        for suffix in suffixes:
            if name.endswith(f' {suffix}'):
                name = name[:-len(f' {suffix}')]
        # Don't remove 'city' as it's part of names like "Man City", "Leicester City"
        return name.strip()

    @staticmethod
    def _to_hyphen_key(name: str) -> str:
        """Convert team name to hyphen format for matching."""
        if not name:
            return ''
        name = name.lower().strip()
        name = name.replace("'", '').replace('.', '').replace(' ', '-')
        return name

    def _match_team_name(self, target_name: str, candidates: list) -> Optional[str]:
        """Find best matching team name from candidates using fuzzy matching."""
        if not target_name or not candidates:
            return None

        target_norm = self._normalize_team_name(target_name)
        target_hyphen = self._to_hyphen_key(target_name)

        # 1. Exact match
        if target_norm in [self._normalize_team_name(c) for c in candidates]:
            for c in candidates:
                if self._normalize_team_name(c) == target_norm:
                    return c

        # 2. Hyphen key match
        if target_hyphen in [self._to_hyphen_key(c) for c in candidates]:
            for c in candidates:
                if self._to_hyphen_key(c) == target_hyphen:
                    return c

        # 3. Substring/prefix matching
        for candidate in candidates:
            cand_norm = self._normalize_team_name(candidate)
            cand_hyphen = self._to_hyphen_key(candidate)

            # Substring match
            if (target_norm in cand_norm and len(target_norm) > 3) or \
               (cand_norm in target_norm and len(cand_norm) > 3):
                return candidate

            # Hyphen key substring match
            if (target_hyphen in cand_hyphen and len(target_hyphen) > 3) or \
               (cand_hyphen in target_hyphen and len(cand_hyphen) > 3):
                return candidate

            # Prefix match (first 4 chars)
            if len(target_norm) >= 4 and len(cand_norm) >= 4 and target_norm[:4] == cand_norm[:4]:
                return candidate

            if len(target_hyphen) >= 4 and len(cand_hyphen) >= 4 and target_hyphen[:4] == cand_hyphen[:4]:
                return candidate

        return None

    def _match_team_key(self, team_name: str, xg_by_match: Dict, is_home: bool) -> Optional[str]:
        """Find the matching team key from xg_by_match cache."""
        if is_home:
            candidates = set(h for (h, a) in xg_by_match.keys())
        else:
            candidates = set(a for (h, a) in xg_by_match.keys())

        return self._match_team_name(team_name, list(candidates))

    def __init__(self, open_matchday_dir: Optional[str] = None):
        if open_matchday_dir is None:
            self.data_dir = Path(__file__).resolve().parent.parent.parent / 'data' / 'raw' / 'open-matchday' / 'data'
        else:
            self.data_dir = Path(open_matchday_dir)
        self._xg_cache: Dict[str, Dict] = {}

    def _estimate_xg_from_stats(self, shots: str, shots_on_target: str) -> float:
        """Estime le xG depuis les tirs et tirs cadrés.
        Approximation: xG ≈ tirs_cadrés * 0.3 + (tirs - tirs_cadrés) * 0.05
        """
        try:
            shots = float(shots) if shots else 0
            sot = float(shots_on_target) if shots_on_target else 0
        except (ValueError, TypeError):
            return 1.5  # Default

        # Approximation simple: tirs cadrés * 0.3 + (tirs - tirs_cadrés) * 0.05
        xg = sot * 0.3 + max(0, shots - sot) * 0.05
        return max(0.3, min(4.0, xg))  # Clamp between 0.3 and 4.0

    def _load_xg(self, league_dir: Path) -> Dict:
        """Charge les xG pour un championnat."""
        cache_key = str(league_dir)
        if cache_key in self._xg_cache:
            return self._xg_cache[cache_key]

        xg_by_match: Dict = {}
        for filename in ['results_2627.csv', 'fixtures_2627.csv']:
            filepath = league_dir / filename
            if not filepath.exists():
                continue
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        key = (row.get('home', '') or row.get('HomeTeam', ''),
                               row.get('away', '') or row.get('AwayTeam', ''))

                        # Try explicit xG columns first
                        xg_home = row.get('xG_home') or row.get('Home_xG')
                        xg_away = row.get('xG_away') or row.get('Away_xG')

                        # If not available, estimate from shots/shots on target
                        if xg_home is None:
                            shots_h = row.get('home_shots') or row.get('HomeShots') or row.get('HS')
                            sot_h = row.get('home_target') or row.get('HomeTarget') or row.get('HST')
                            xg_home = self._estimate_xg_from_stats(shots_h, sot_h)
                        else:
                            try:
                                xg_home = float(xg_home)
                            except (ValueError, TypeError):
                                shots_h = row.get('home_shots') or row.get('HomeShots') or row.get('HS')
                                sot_h = row.get('home_target') or row.get('HomeTarget') or row.get('HST')
                                xg_home = self._estimate_xg_from_stats(shots_h, sot_h)

                        if xg_away is None:
                            shots_a = row.get('away_shots') or row.get('AwayShots') or row.get('AS')
                            sot_a = row.get('away_target') or row.get('AwayTarget') or row.get('AST')
                            xg_away = self._estimate_xg_from_stats(shots_a, sot_a)
                        else:
                            try:
                                xg_away = float(xg_away)
                            except (ValueError, TypeError):
                                shots_a = row.get('away_shots') or row.get('AwayShots') or row.get('AS')
                                sot_a = row.get('away_target') or row.get('AwayTarget') or row.get('AST')
                                xg_away = self._estimate_xg_from_stats(shots_a, sot_a)

                        xg_by_match[key] = {
                            'xG_home': round(xg_home, 2),
                            'xG_away': round(xg_away, 2),
                        }
            except Exception:
                pass

        self._xg_cache[cache_key] = xg_by_match
        return xg_by_match

    def get_xg(self, home_team: str, away_team: str, league_key: str) -> Optional[Dict]:
        """Retourne les xG pour un match donné."""
        league_dir = self.data_dir / league_key
        if not league_dir.exists():
            return None
        xg_by_match = self._load_xg(league_dir)

        # Try exact match first
        result = xg_by_match.get((home_team, away_team))
        if result and result['xG_home'] > 0.3 and result['xG_away'] > 0.3:
            return result

        # Try fuzzy matching on team names
        home_key = self._match_team_key(home_team, xg_by_match, is_home=True)
        away_key = self._match_team_key(away_team, xg_by_match, is_home=False)

        if home_key and away_key:
            result = xg_by_match.get((home_key, away_key))
            if result and result['xG_home'] > 0.3 and result['xG_away'] > 0.3:
                return result

        # Calculate team averages from historical data
        home_xg_list = []
        away_xg_list = []

        # Collect all unique team names from cache
        all_home_teams = set()
        all_away_teams = set()
        for (h, a) in xg_by_match.keys():
            all_home_teams.add(h)
            all_away_teams.add(a)

        # Find matching team names
        matched_home = self._match_team_name(home_team, list(all_home_teams))
        matched_away = self._match_team_name(away_team, list(all_away_teams))

        # Use matched names for averaging
        effective_home = matched_home if matched_home else home_team
        effective_away = matched_away if matched_away else away_team

        for (h, a), xg in xg_by_match.items():
            # Home team xG (when team plays at home) - filter out default 0.3 values
            if (h == effective_home or h == home_team) and xg['xG_home'] > 0.3:
                home_xg_list.append(xg['xG_home'])
            if (h == effective_away or h == away_team) and xg['xG_away'] > 0.3:
                away_xg_list.append(xg['xG_away'])

            # Away team playing at home (reverse fixture)
            if (a == effective_home or a == home_team) and xg['xG_away'] > 0.3:
                home_xg_list.append(xg['xG_away'])
            if (a == effective_away or a == away_team) and xg['xG_home'] > 0.3:
                away_xg_list.append(xg['xG_home'])

        # Calculate averages (filter out default 0.3 values)
        import statistics
        avg_home_xg = statistics.mean(home_xg_list) if home_xg_list else 1.5
        avg_away_xg = statistics.mean(away_xg_list) if away_xg_list else 1.2

        return {
            'xG_home': round(avg_home_xg, 2),
            'xG_away': round(avg_away_xg, 2)
        }