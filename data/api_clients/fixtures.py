"""
FixturesClient - Récupération des matchs via open-matchday (CSV local)
Fournit get_todays_matches(), get_tomorrows_matches(), get_fixtures() sur 30 jours.
"""

import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional

# Mapping championnat open-matchday -> nom lisible
LEAGUE_NAMES = {
    'ENG_1_premier-league': 'Premier League',
    'ENG_2_championship': 'Championship',
    'ENG_3_league-one': 'League One',
    'ENG_4_league-two': 'League Two',
    'ENG_5_national-league': 'National League',
    'ENG_6_national-league-north': 'National League North',
    'ENG_6_national-league-south': 'National League South',
    'ENG_7_northern-premier-league': 'Northern Premier League',
    'ENG_CUP_fa-cup': 'FA Cup',
    'ENG_CUP_efl-cup': 'EFL Cup',
    'FRA_1_ligue-1': 'Ligue 1',
    'FRA_2_ligue-2': 'Ligue 2',
    'GER_1_bundesliga': 'Bundesliga',
    'GER_2_2-bundesliga': '2. Bundesliga',
    'GER_3_3-liga': '3. Liga',
    'GER_CUP_dfb-pokal': 'DFB-Pokal',
    'ITA_1_serie-a': 'Serie A',
    'ITA_2_serie-b': 'Serie B',
    'ITA_CUP_coppa-italia': 'Coppa Italia',
    'ESP_1_la-liga': 'La Liga',
    'ESP_2_segunda-division': 'Segunda Division',
    'ESP_CUP_copa-del-rey': 'Copa del Rey',
    'NED_1_eredivisie': 'Eredivisie',
    'NED_2_eerste-divisie': 'Eerste Divisie',
    'NED_CUP_knvb-beker': 'KNVB Beker',
    'POR_1_primeira-liga': 'Primeira Liga',
    'POR_CUP_taca-de-portugal': 'Taca de Portugal',
    'TUR_1_super-lig': 'Süper Lig',
    'SCO_1_premiership': 'Scottish Premiership',
    'SCO_2_championship': 'Scottish Championship',
    'SCO_3_league-one': 'Scottish League One',
    'SCO_4_league-two': 'Scottish League Two',
    'SCO_CUP_league-cup': 'Scottish League Cup',
    'SCO_CUP_scottish-cup': 'Scottish Cup',
    'USA_1_mls': 'MLS',
    'BRA_1_serie-a': 'Brasileirao',
    'BRA_2_serie-b': 'Serie B (Brazil)',
    'MLS': 'MLS',
    'AUS_1_a-league': 'A-League',
    'AUT_1_bundesliga': 'Austrian Bundesliga',
    'AUT_CUP_ofb-cup': 'Austrian Cup',
    'BEL_1_pro-league': 'Belgian Pro League',
    'BEL_U21_pro-league': 'Belgian U21 Pro League',
    'CRO_1_hnl': 'Croatian HNL',
    'CYP_1_first-division': 'Cypriot First Division',
    'CZE_1_chance-liga': 'Czech Chance Liga',
    'DEN_1_superliga': 'Danish Superliga',
    'FIN_1_veikkausliiga': 'Finnish Veikkausliiga',
    'GRE_1_super-league': 'Greek Super League',
    'IRL_2_first-division': 'Irish First Division',
    'IRL_3_national-league': 'Irish National League',
    'JPN_1_j1-league': 'J1 League',
    'JPN_2_j2-league': 'J2 League',
    'KAZ_1_premier-league': 'Kazakhstan Premier League',
    'MEX_1_liga-mx': 'Liga MX',
    'MEX_2_liga-expansion': 'Liga Expansion',
    'NOR_1_eliteserien': 'Eliteserien',
    'POL_1_ekstraklasa': 'Polish Ekstraklasa',
    'POL_2_division-1': 'Polish Division 1',
    'POL_3_division-2': 'Polish Division 2',
    'ROU_1_liga-1': 'Romanian Liga 1',
    'RUS_1_premier-liga': 'Russian Premier League',
    'SUI_1_super-league': 'Swiss Super League',
    'SUI_CUP_swiss-cup': 'Swiss Cup',
    'SVK_1_nike-liga': 'Slovak Niké Liga',
    'SVN_1_prva-liga': 'Slovenian Prva Liga',
    'SWE_1_allsvenskan': 'Swedish Allsvenskan',
    'UKR_1_premier-league': 'Ukrainian Premier League',
    'WAL_1_cymru-premier': 'Welsh Cymru Premier',
    'WAL_2_cymru-north': 'Welsh Cymru North',
    'WAL_3_cymru-south': 'Welsh Cymru South',
    'UEFA_1_champions-league': 'Champions League',
    'UEFA_1_europa-league': 'Europa League',
    'UEFA_1_conference-league': 'Conference League',
}

COMPETITION_CATEGORIES = {
    'FA Cup': 'Coupe nationale',
    'EFL Cup': 'Coupe nationale',
    'DFB-Pokal': 'Coupe nationale',
    'Coppa Italia': 'Coupe nationale',
    'Copa del Rey': 'Coupe nationale',
    'Taca de Portugal': 'Coupe nationale',
    'Scottish Cup': 'Coupe nationale',
}


class FixturesClient:
    def __init__(self, open_matchday_dir: Optional[str] = None):
        if open_matchday_dir is None:
            self.data_dir = Path(__file__).resolve().parent.parent.parent / 'data' / 'raw' / 'open-matchday' / 'data'
        else:
            self.data_dir = Path(open_matchday_dir)

    def _read_fixtures(self, league_dir: Path) -> List[Dict]:
        """Lit le fichier fixtures_2627.csv d'un championnat."""
        fixtures_file = league_dir / 'fixtures_2627.csv'
        if not fixtures_file.exists():
            return []
        matches = []
        try:
            with open(fixtures_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    matches.append(row)
        except Exception:
            pass
        return matches

    def _parse_date(self, date_str: str) -> Optional[date]:
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    def get_all_matches(self) -> List[Dict]:
        """Récupère tous les matchs de tous les championnats disponibles."""
        all_matches = []
        if not self.data_dir.exists():
            return all_matches

        for league_dir in sorted(self.data_dir.iterdir()):
            if not league_dir.is_dir():
                continue
            league_key = league_dir.name
            league_name = LEAGUE_NAMES.get(league_key, league_key)
            competition_type = COMPETITION_CATEGORIES.get(league_name, 'Championnat')

            for m in self._read_fixtures(league_dir):
                match_date = self._parse_date(m.get('date', ''))
                if not match_date:
                    continue
                all_matches.append({
                    'date': m['date'],
                    'time': m.get('time', ''),
                    'home_team': m.get('home', ''),
                    'away_team': m.get('away', ''),
                    'league': league_name,
                    'competition_type': competition_type,
                    'source_league_key': league_key,
                    'gw': m.get('gw', ''),
                })
        return all_matches

    def get_todays_matches(self) -> List[Dict]:
        """Retourne tous les matchs du jour (date du système)."""
        today = date.today()
        return [m for m in self.get_all_matches() if self._parse_date(m['date']) == today]

    def get_tomorrows_matches(self) -> List[Dict]:
        """Retourne tous les matchs de demain."""
        tomorrow = date.today() + timedelta(days=1)
        return [m for m in self.get_all_matches() if self._parse_date(m['date']) == tomorrow]

    def get_fixtures(self, days: int = 30) -> List[Dict]:
        """Retourne tous les matchs sur les prochains `days` jours."""
        today = date.today()
        end_date = today + timedelta(days=days)
        return [
            m for m in self.get_all_matches()
            if today <= self._parse_date(m['date']) <= end_date
        ]