"""
OddsClient - Récupération et comparaison des cotes bookmakers
Utilise les fichiers odds_1x2_2627.csv et odds_fixtures_2627.csv de open-matchday.
"""

import csv
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import List, Dict, Optional


# Noms d'équipes exacts du JSON Unibet live (pour matching direct)
# Ces noms sont issus de l'analyse du fichier unibet_odds_live.json
LIVE_ODDS_BUNDES_TEAMS = {
    # Equipes Bundesliga
    'Augsburg', 'Bayern Munich', 'Cologne', 'Dortmund', 'Ein.Frankfurt',
    'Fribourg', 'Hambourg', 'Hoffenheim', 'Leverkusen', 'M Gladbach',
    'Mayence', 'Paderborn', 'RB Leipzig', 'SV Elversberg', 'Schalke 04',
    'Stuttgart', 'Union Berlin', 'Werder Bremen', 'Werder Brême',
    # Equipes 2. Bundesliga (si présentes dans unibet)
    'Braunschweig', 'Karlsruhe', 'Hertha Berlin', 'Darmstadt', 'Kiel',
    'Hannover 96', 'Dresden', 'Cottbus',
}
# Mapping des noms des fixtures vers les noms du JSON Unibet live
# Ces mappings couvrent les équipes de Bundesliga et 2. Bundesliga
# Clés = noms normalisés (lowercase, sans préfixes '1. ', '07 ', 'fc ', 'sv ', sans accents)
FIXTURE_TO_LIVE_ODDS = {
    # Bundesliga - noms courts (après normalisation, sans accents)
    'koln': 'Cologne',
    'augsburg': 'Augsburg',
    'dortmund': 'Dortmund',
    'paderborn': 'Paderborn',
    'sv elversberg': 'SV Elversberg',
    'stuttgart': 'Stuttgart',
    'union berlin': 'Union Berlin',
    'm gladbach': "M'Gladbach",
    'ein frankfurt': 'Ein.Frankfurt',
    'mainz': 'Mayence',
    'freiburg': 'Fribourg',
    'hoffenheim': 'Hoffenheim',
    'bayern munchen': 'Bayern Munich',
    'werder breme': 'Werder Brême',  # accent dans unibet
    'leverkusen': 'Leverkusen',
    'hambourg': 'Hambourg',
    'schalke 04': 'Schalke 04',
    'rb leipzig': 'RB Leipzig',
    # 2. Bundesliga (si présentes dans unibet)
    'braunschweig': 'Braunschweig',
    'karlsruhe': 'Karlsruhe',
    'hertha berlin': 'Hertha Berlin',
    'darmstadt': 'Darmstadt',
    'kiel': 'Kiel',
    'hannover 96': 'Hannover 96',
    'dresden': 'Dresden',
    'cottbus': 'Cottbus',
    # Noms complets des fixtures (sans préfixes)
    '1 fc koln': 'Cologne',
    'fc augsburg': 'Augsburg',
    'vfb stuttgart': 'Stuttgart',
    '1 fc union berlin': 'Union Berlin',
    'borussia monchengladbach': "M'Gladbach",
    'eintracht frankfurt': 'Ein.Frankfurt',
    '1 fsv mainz 05': 'Mayence',
    'sc freiburg': 'Fribourg',
    'tsg hoffenheim': 'Hoffenheim',
    'fc bayern munchen': 'Bayern Munich',
    'sv werder bremen': 'Werder Brême',  # accent dans unibet
    'bayer 04 leverkusen': 'Leverkusen',
    'hamburger sv': 'Hambourg',
    'fc schalke 04': 'Schalke 04',
    'rb leipzig': 'RB Leipzig',
    'bayer leverkusen': 'Leverkusen',
    'eintracht braunschweig': 'Braunschweig',
    'karlsruher sc': 'Karlsruhe',
    'hertha bsc': 'Hertha Berlin',
    'sv darmstadt 98': 'Darmstadt',
    'holstein kiel': 'Kiel',
    'hannover 96': 'Hannover 96',
    'dynamo dresden': 'Dresden',
    'energie cottbus': 'Cottbus',
}

class OddsClient:
    def __init__(self, open_matchday_dir: Optional[str] = None):
        if open_matchday_dir is None:
            self.data_dir = Path(__file__).resolve().parent.parent.parent / 'data' / 'raw' / 'open-matchday' / 'data'
        else:
            self.data_dir = Path(open_matchday_dir)
        self._odds_cache: Dict[str, Dict] = {}
        self._live_odds_cache: Optional[Dict] = None

    def _parse_date(self, date_str: str) -> Optional[date]:
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    @staticmethod
    def _team_key(name: str) -> str:
        """Normalise un nom d'équipe pour la comparaison."""
        if not name:
            return ''
        # Supprimer apostrophes, points, et normaliser
        name = name.lower().strip()
        name = name.replace("'", '').replace('.', '').replace('-', ' ')
        # Supprimer mots communs UNIQUEMENT à la fin du nom
        common_suffixes = ['fc', 'afc', 'cf', 'sc', 'ac', 'as', 'rc', 'rcs', 'united', 'town', 'rovers', 'wanderers', 'athletic', 'athletico']
        for suffix in common_suffixes:
            if name.endswith(f' {suffix}'):
                name = name[:-len(f' {suffix}')]
        # Ne PAS supprimer 'city' car il fait partie de noms comme "Man City", "Leicester City", etc.
        return name.strip()

    @staticmethod
    def _parse_match_id(match_id: str) -> Optional[tuple]:
        """
        Parse un match_id du format: ENG_20261127T2000_nottingham_vs_chelsea
        ou ENG_20261122T1630_liverpool_vs_manchester-united
        Retourne (home_team, away_team) ou None.
        """
        # Accepter tirets dans les noms d'équipes
        match = re.match(r'^[A-Z]+_\d{8}T\d{4}_([a-z-]+)_vs_([a-z-]+)$', match_id)
        if match:
            return match.group(1), match.group(2)
        return None

    def _load_live_odds(self) -> Dict:
        """Charge les cotes live depuis le fichier JSON."""
        if self._live_odds_cache is not None:
            return self._live_odds_cache

        # Use explicit path since __file__ doesn't work in module context
        live_odds_file = Path('C:/Users/cedri/Pictures/Screenshots/football-data-pipeline/data/raw/unibet_odds_live.json')
        if not live_odds_file.exists():
            self._live_odds_cache = {}
            return {}

        try:
            with open(live_odds_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            # Convertir en format compatible: (home, away) -> odds
            live_odds = {}
            for league_name, league_data in data.get('leagues', {}).items():
                for match in league_data.get('matches', []):
                    home = match['home']
                    away = match['away']
                    key = (home, away)
                    live_odds[key] = {
                        'home': str(match['home_odds']),
                        'draw': str(match['draw_odds']),
                        'away': str(match['away_odds']),
                        'over_2.5': None,
                        'under_2.5': None,
                    }
            self._live_odds_cache = live_odds
            return live_odds
        except Exception:
            self._live_odds_cache = {}
            return {}

    def _load_odds(self, league_dir: Path) -> Dict:
        """Charge les cotes pour un championnat donné."""
        cache_key = str(league_dir)
        if cache_key in self._odds_cache:
            return self._odds_cache[cache_key]

        odds_by_match: Dict = {}
        odds_1x2_file = league_dir / 'odds_1x2_2627.csv'
        odds_fixtures_file = league_dir / 'odds_fixtures_2627.csv'

        for filepath in [odds_1x2_file, odds_fixtures_file]:
            if not filepath.exists():
                continue
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        # Pour odds_1x2_2627.csv: teams sont dans match_id
                        match_id = row.get('match_id', '').strip()
                        if match_id:
                            parsed = self._parse_match_id(match_id)
                            if parsed:
                                home_raw, away_raw = parsed
                                # Pour match_id: utiliser le nom brut sans suppression de suffixes
                                home = home_raw.replace('-', ' ').title()
                                away = away_raw.replace('-', ' ').title()
                                # Clé de cache sans normalisation agressive
                                key = (home_raw, away_raw)
                            else:
                                continue
                        else:
                            home = row.get('home', '').strip()
                            away = row.get('away', '').strip()
                            if not home or not away:
                                continue
                            key = (self._team_key(home), self._team_key(away))
                        book_home = (row.get('home_odds') or row.get('B365H') or row.get('PSH') or
                                     row.get('home') or '')
                        book_draw = (row.get('draw_odds') or row.get('B365D') or row.get('PSD') or
                                     row.get('draw') or '')
                        book_away = (row.get('away_odds') or row.get('B365A') or row.get('PSA') or
                                     row.get('away') or '')

                        odds_by_match[key] = {
                            'home': book_home,
                            'draw': book_draw,
                            'away': book_away,
                            'over_2.5': row.get('over_2.5') or row.get('over_25'),
                            'under_2.5': row.get('under_2.5') or row.get('under_25'),
                        }
            except Exception:
                pass

        self._odds_cache[cache_key] = odds_by_match
        return odds_by_match

    # Mapping d'abréviations communes
    TEAM_ABBREVIATIONS = {
    'man city': 'manchester-city',
    'man utd': 'manchester-united',
    'man united': 'manchester-united',
    'nottm forest': 'nottingham-forest',
    'notts forest': 'nottingham-forest',
    'spurs': 'tottenham-hotspur',
    'wolves': 'wolverhampton-wanderers',
    'qpr': 'queens-park-rangers',
    'west brom': 'west-bromwich-albion',
    'west ham': 'west-ham-united',
    'sheff utd': 'sheffield-united',
    'sheff wed': 'sheffield-wednesday',
    'middlesbrough': 'middlesbrough',
    'leeds utd': 'leeds-united',
    'norwich': 'norwich-city',
    'stoke': 'stoke-city',
    'hull': 'hull-city',
    'swansea': 'swansea-city',
    'cardiff': 'cardiff-city',
    'reading': 'reading',
    'derby': 'derby-county',
    'nottm': 'nottingham',
    # German teams (format match_id odds) - avec noms Unibet variants
    'b-monchengladbach': 'borussia-mönchengladbach',
    'monchengladbach': 'borussia-mönchengladbach',
    'dortmund': 'borussia-dortmund',
    'bayern': 'bayern-munich',
    'bayern-munich': 'bayern-munich',
    'schalke': 'fc-schalke-04',
    'vfb-stuttgart': 'vf-b Stuttgart',
    'augsburg': 'fc-augsburg',
    'mainz': 'mainz-05',
    'mayence': 'mainz-05',
    'union-berlin': 'union-berlin',
    'rb-leipzig': 'rb-leipzig',
    'eintracht-frankfurt': 'eintracht-frankfurt',
    'hoffenheim': 'tg-hoffenheim',
    'werder-bremen': 'werder-bremen',
    'hamburger': 'hamburger-sv',
    'hambourg': 'hamburger-sv',
    'koln': 'fc-koeln',
    'cologne': 'fc-koeln',
    'fribourg': 'sc-freiburg',
    'leverkusen': 'bayer-leverkusen',
    'mg': 'borussia-mönchengladbach',
    "m'gladbach": 'borussia-mönchengladbach',
    'ein.frankfurt': 'eintracht-frankfurt',
    'paderborn': 'sc-paderborn-07',
    'elversberg': 'sv-07-elversberg',
    'dresden': 'dynamo-dresden',
    'cottbus': 'energie-cottbus',
    'braunschweig': 'eintracht-braunschweig',
    'karlsruhe': 'karlsruher-sc',
    'hertha': 'hertha-bsc',
    'darmstadt': 'sv-darmstadt-98',
    'kiel': 'holstein-kiel',
    'hannover': 'hannover-96',
}

    @staticmethod
    def _to_hyphen_key(name: str) -> str:
        """Convertit un nom d'équipe en format tiret pour correspondre aux clés match_id."""
        if not name:
            return ''
        name = name.lower().strip()
        # Vérifier les abréviations
        for abbr, full in OddsClient.TEAM_ABBREVIATIONS.items():
            if name == abbr or name.replace('-', ' ') == abbr:
                return full
        name = name.replace("'", '').replace('.', '').replace(' ', '-')
        return name

    def _to_match_id_key(self, name: str) -> str:
        """Convertit un nom d'équipe complet en format abrégé match_id (ex: 'Borussia Mönchengladbach' -> 'b-monchengladbach')."""
        if not name:
            return ''

        # Strip accents and normalize using Unicode normalization
        import unicodedata
        name = unicodedata.normalize('NFD', name.lower().strip())
        # Remove combining diacritical marks
        name = ''.join(c for c in name if unicodedata.category(c) != 'Mn')
        name = name.replace(' ', '-').replace("'", '').replace('.', '')

        # Mapping direct pour les équipes allemandes (format match_id)
        # Note: keys use hyphens because the default logic converts spaces to hyphens
        match_id_mappings = {
            'borussia-monchengladbach': 'b-monchengladbach',
            'monchengladbach': 'b-monchengladbach',
            'borussia-dortmund': 'dortmund',
            'dortmund': 'dortmund',
            'bayern-munich': 'bayern-munich',
            'bayern-munchen': 'bayern-munich',
            'fc-schalke-04': 'schalke',
            'schalke-04': 'schalke',
            'vfb-stuttgart': 'vfb-stuttgart',
            'vf-b-stuttgart': 'vfb-stuttgart',
            'fc-augsburg': 'augsburg',
            'mainz-05': 'mainz',
            '1.-fsv-mainz-05': 'mainz',
            'union-berlin': 'union-berlin',
            '1.-fc-union-berlin': 'union-berlin',
            'rb-leipzig': 'rb-leipzig',
            'eintracht-frankfurt': 'eintracht-frankfurt',
            'tg-hoffenheim': 'hoffenheim',
            'tsg-hoffenheim': 'hoffenheim',
            'werder-bremen': 'werder-bremen',
            'hamburger-sv': 'hamburger',
            'hsv': 'hamburger',
            'bayer-leverkusen': 'bayer-leverkusen',
            'sc-paderborn-07': 'paderborn',
            'fc-koln': 'koln',
            '1.-fc-koln': 'koln',
            'sc-freiburg': 'freiburg',
            'tsg-1899-hoffenheim': 'hoffenheim',
            # Additional mappings for upcoming Bundesliga matches
            'hamburger-sv': 'hamburger',
            'fc-schalke-04': 'schalke',
            'fc-koeln': 'koln',
            '1.-fc-koeln': 'koln',
            'fc-koeln': 'koln',
            'borussia-dortmund': 'dortmund',
            'fc-augsburg': 'augsburg',
            'sc-paderborn-07': 'paderborn',
            'sv-07-elversberg': 'elversberg',
            'vfb-stuttgart': 'vfb-stuttgart',
            '1.-fc-union-berlin': 'union-berlin',
            'rb-leipzig': 'rb-leipzig',
            'eintracht-frankfurt': 'eintracht-frankfurt',
            'bayer-leverkusen': 'bayer-leverkusen',
            # Unibet live odds format mappings
            'hambourg': 'hamburger',
            'cologne': 'koln',
            'mayence': 'mainz',
            'fribourg': 'freiburg',
            'leverkusen': 'bayer-leverkusen',
            "m'gladbach": 'b-monchengladbach',
            'ein.frankfurt': 'eintracht-frankfurt',
            'paderborn': 'paderborn',
            'elversberg': 'elversberg',
        }
        if name in match_id_mappings:
            return match_id_mappings[name]
        # Default: use _to_hyphen_key logic
        name = name.replace("'", '').replace('.', '').replace(' ', '-')
        return name

    def _normalize_for_live_odds(self, name: str) -> str:
        """Normalise un nom d'équipe pour matcher avec le format Unibet live odds.

        Utilise le mapping FIXTURE_TO_LIVE_ODDS pour convertir les noms
        des fixtures (ex: '1. FC Köln') vers les noms Unibet (ex: 'Cologne').
        Si pas de correspondance, retourne le nom tel quel.
        """
        if not name:
            return ''

        import unicodedata
        # Strip accents and lowercase
        normalized = unicodedata.normalize('NFD', name.lower().strip())
        normalized = ''.join(c for c in normalized if unicodedata.category(c) != 'Mn')

        # Enlever préfixes courants
        normalized = normalized.replace('1. ', '').replace(' 07', '').replace(' 07', '')
        normalized = normalized.replace(' fc ', ' ').replace('fc ', '').replace('fc', '')
        normalized = normalized.replace(' sv ', ' ').replace('sv ', '').replace('sv', '')
        normalized = normalized.replace(' sc ', ' ').replace('sc ', '').replace('sc', '').strip()

        # 1. D'abord essayer le texte normalisé complet
        if normalized in FIXTURE_TO_LIVE_ODDS:
            return FIXTURE_TO_LIVE_ODDS[normalized]

        # 2. Essayer chaque clé du mapping qui est une sous-chaîne du texte normalisé
        # Trier les clés par longueur décroissante (plus longues d'abord)
        sorted_keys = sorted(FIXTURE_TO_LIVE_ODDS.keys(), key=len, reverse=True)
        for key in sorted_keys:
            if key in normalized:
                return FIXTURE_TO_LIVE_ODDS[key]

        # 3. Fallback : essayer chaque mot individuel
        words = normalized.split()
        for word in words:
            if word in FIXTURE_TO_LIVE_ODDS:
                return FIXTURE_TO_LIVE_ODDS[word]

        # 4. Fallback ultime : return tel quel pour que le fallback CSV soit tenté
        return name

    def get_odds(self, home_team: str, away_team: str, league_key: str) -> Optional[Dict]:
        """Retourne les cotes bookmakers pour un match donné.
        Priorité: 1. Live odds (Unibet live) 2. CSV cache (Open-matchday)"""
        # 1. D'abord essayer les cotes live (Unibet)
        live_odds = self._load_live_odds()
        if live_odds:
            # Normaliser les noms pour matcher avec le format Unibet
            home_norm = self._normalize_for_live_odds(home_team)
            away_norm = self._normalize_for_live_odds(away_team)

            # Essayer clé directe avec noms normalisés
            key = (home_norm, away_norm)
            if key in live_odds:
                return live_odds[key]
            # Essayer ordre inverse
            key_rev = (away_norm, home_norm)
            if key_rev in live_odds:
                return live_odds[key_rev]

            # Fallback: essayer clé brute (au cas où les noms correspondent déjà)
            key_raw = (home_team, away_team)
            if key_raw in live_odds:
                return live_odds[key_raw]
            key_rev_raw = (away_team, home_team)
            if key_rev_raw in live_odds:
                return live_odds[key_rev_raw]

        # 2. Fallback sur les CSV (Open-matchday)
        league_dir = self.data_dir / league_key
        if not league_dir.exists():
            return None

        odds_by_match = self._load_odds(league_dir)
        if not odds_by_match:
            return None

        # Essayer plusieurs formats de clés
        home_normalized = self._team_key(home_team)
        away_normalized = self._team_key(away_team)
        home_hyphen = self._to_hyphen_key(home_team)
        away_hyphen = self._to_hyphen_key(away_team)
        # Nouveau: clé au format match_id abrégé
        home_match_id = self._to_match_id_key(home_team)
        away_match_id = self._to_match_id_key(away_team)

        # 1. Exact match avec clé au format match_id (PRIORITAIRE car format cache)
        key = (home_match_id, away_match_id)
        if key in odds_by_match:
            return odds_by_match[key]

        # 2. Exact match avec clé normalisée
        key = (home_normalized, away_normalized)
        if key in odds_by_match:
            return odds_by_match[key]

        # 3. Exact match avec clé tiret
        key = (home_hyphen, away_hyphen)
        if key in odds_by_match:
            return odds_by_match[key]

        # 4. Fuzzy match: substring/prefix
        for cache_key, odds in odds_by_match.items():
            cache_home, cache_away = cache_key
            # Substring match
            if (cache_home in home_normalized and cache_away in away_normalized) or \
               (home_normalized in cache_home and away_normalized in cache_away):
                return odds
            # Substring match avec tiret
            if (cache_home in home_hyphen and cache_away in away_hyphen) or \
               (home_hyphen in cache_home and away_hyphen in cache_away):
                return odds
            # Prefix match (first 4 chars)
            if len(cache_home) >= 4 and len(home_normalized) >= 4 and cache_home[:4] == home_normalized[:4]:
                if len(cache_away) >= 4 and len(away_normalized) >= 4 and cache_away[:4] == away_normalized[:4]:
                    return odds

        return None

    def get_all_odds_for_matches(self, matches: List[Dict]) -> Dict[str, Optional[Dict]]:
        """Retourne les cotes pour une liste de matchs, indexées par match_key."""
        result = {}
        for m in matches:
            key = f"{m['home_team']}|{m['away_team']}|{m['date']}"
            odds = self.get_odds(m['home_team'], m['away_team'], m['source_league_key'])
            result[key] = odds
        return result