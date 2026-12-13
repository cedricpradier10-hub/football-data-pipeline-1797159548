#!/usr/bin/env python3
"""
Football Data Pipeline - Unified Ingestion Script
Combines: open-matchday, football-data.co.uk, football-charts MCP, soccerdata
"""

import os
import sys
import yaml
import pandas as pd
import requests
import subprocess
import logging
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent))

try:
    import soccerdata as sd
except ImportError:
    sd = None

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/ingest.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


@dataclass
class MatchRecord:
    """Normalized match record across all sources"""
    match_id: str
    source: str
    league: str
    country: str
    season: str
    date: str
    home_team: str
    away_team: str
    home_score: Optional[int]
    away_score: Optional[int]
    ht_home_score: Optional[int]
    ht_away_score: Optional[int]
    result: Optional[str]
    attendance: Optional[int]
    referee: Optional[str]
    stadium: Optional[str]
    xG_home: Optional[float]
    xG_away: Optional[float]
    shots_home: Optional[int]
    shots_away: Optional[int]
    shots_on_target_home: Optional[int]
    shots_on_target_away: Optional[int]
    corners_home: Optional[int]
    corners_away: Optional[int]
    cards_yellow_home: Optional[int]
    cards_yellow_away: Optional[int]
    cards_red_home: Optional[int]
    cards_red_away: Optional[int]
    elo_home_pre: Optional[float]
    elo_away_pre: Optional[float]
    market_value_home: Optional[float]
    market_value_away: Optional[float]
    odds_home: Optional[float]
    odds_draw: Optional[float]
    odds_away: Optional[float]
    goal_times: Optional[str]
    first_goal_time: Optional[int]
    created_at: str
    updated_at: str


class ConfigLoader:
    """Load and validate configuration from sources.yaml"""

    def __init__(self, config_path: str = "config/sources.yaml"):
        self.config_path = Path(config_path)
        self.config = self._load()

    def _load(self) -> Dict:
        with open(self.config_path, 'r') as f:
            return yaml.safe_load(f)

    def get_source(self, name: str) -> Dict:
        return self.config.get(name, {})


class OpenMatchdayIngestor:
    """Ingest data from open-matchday GitHub repo"""

    def __init__(self, config: Dict):
        self.config = config
        self.repo_url = config['repo_url']
        self.local_path = Path(config['local_path'])
        self.branch = config['branch']
        self.season = config['season']
        self.files = config['files']

    def clone_or_pull(self) -> bool:
        """Clone repo or pull latest changes"""
        try:
            if self.local_path.exists():
                logger.info(f"Pulling latest from {self.repo_url}")
                result = subprocess.run(
                    ['git', '-C', str(self.local_path), 'pull', 'origin', self.branch],
                    capture_output=True, text=True, timeout=60
                )
                if result.returncode != 0:
                    logger.error(f"Git pull failed: {result.stderr}")
                    return False
            else:
                logger.info(f"Cloning {self.repo_url} to {self.local_path}")
                self.local_path.parent.mkdir(parents=True, exist_ok=True)
                result = subprocess.run(
                    ['git', 'clone', '--depth', '1', '--branch', self.branch,
                     self.repo_url, str(self.local_path)],
                    capture_output=True, text=True, timeout=120
                )
                if result.returncode != 0:
                    logger.error(f"Git clone failed: {result.stderr}")
                    return False
            return True
        except subprocess.TimeoutExpired:
            logger.error("Git operation timed out")
            return False
        except Exception as e:
            logger.error(f"Git operation failed: {e}")
            return False

    def ingest(self) -> List[MatchRecord]:
        """Ingest all CSV files and normalize"""
        if not self.clone_or_pull():
            return []

        matches = []
        season_short = self.season.replace('-', '')[-4:]

        for file_name in self.files:
            file_paths = list(self.local_path.rglob(file_name))
            if not file_paths:
                logger.warning(f"File not found: {file_name}")
                continue

            for fp in file_paths:
                try:
                    df = pd.read_csv(fp)
                    league_name = fp.parent.name
                    logger.info(f"Processing {file_name} from {league_name}: {len(df)} rows")

                    for _, row in df.iterrows():
                        match = self._normalize_row(row, league_name, season_short)
                        if match:
                            matches.append(match)
                except Exception as e:
                    logger.error(f"Error processing {fp}: {e}")

        logger.info(f"Open-matchday: {len(matches)} matches ingested")
        return matches

    def _normalize_row(self, row: pd.Series, league: str, season: str) -> Optional[MatchRecord]:
        try:
            match_id_raw = f"{league}_{row.get('home_team', '')}_{row.get('away_team', '')}_{row.get('date', '')}"
            match_id = hashlib.md5(match_id_raw.encode()).hexdigest()[:16]

            date_str = str(row.get('date', ''))
            try:
                parsed_date = pd.to_datetime(date_str).strftime('%Y-%m-%d')
            except:
                parsed_date = date_str

            # Support open-matchday column names (home, away, ft_home, ft_away, etc.)
            home_score = self._safe_int(row.get('home_score') or row.get('FTHG') or row.get('ft_home') or row.get('ft_h'))
            away_score = self._safe_int(row.get('away_score') or row.get('FTAG') or row.get('ft_away') or row.get('ft_a'))
            ht_home = self._safe_int(row.get('ht_home_score') or row.get('HTHG') or row.get('ht_home') or row.get('ht_h'))
            ht_away = self._safe_int(row.get('ht_away_score') or row.get('HTAG') or row.get('ht_away') or row.get('ht_a'))

            result = str(row.get('ft_result') or row.get('result') or row.get('FTR', '')).upper() or None

            return MatchRecord(
                match_id=match_id,
                source='open-matchday',
                league=league,
                country=self._league_to_country(league),
                season=season,
                date=parsed_date,
                home_team=str(row.get('home_team') or row.get('HomeTeam') or row.get('home') or ''),
                away_team=str(row.get('away_team') or row.get('AwayTeam') or row.get('away') or ''),
                home_score=home_score,
                away_score=away_score,
                ht_home_score=ht_home,
                ht_away_score=ht_away,
                result=result,
                attendance=self._safe_int(row.get('attendance')),
                referee=str(row.get('referee', '')) or None,
                stadium=str(row.get('stadium', '')) or None,
                xG_home=self._safe_float(row.get('xG_home') or row.get('Home_xG') or row.get('xg_home')),
                xG_away=self._safe_float(row.get('xG_away') or row.get('Away_xG') or row.get('xg_away')),
                shots_home=self._safe_int(row.get('shots_home') or row.get('HS') or row.get('home_shots')),
                shots_away=self._safe_int(row.get('shots_away') or row.get('AS') or row.get('away_shots')),
                shots_on_target_home=self._safe_int(row.get('shots_on_target_home') or row.get('HST') or row.get('home_target')),
                shots_on_target_away=self._safe_int(row.get('shots_on_target_away') or row.get('AST') or row.get('away_target')),
                corners_home=self._safe_int(row.get('corners_home') or row.get('HC') or row.get('home_corners')),
                corners_away=self._safe_int(row.get('corners_away') or row.get('AC') or row.get('away_corners')),
                cards_yellow_home=self._safe_int(row.get('cards_yellow_home') or row.get('HY') or row.get('home_yellow')),
                cards_yellow_away=self._safe_int(row.get('cards_yellow_away') or row.get('AY') or row.get('away_yellow')),
                cards_red_home=self._safe_int(row.get('cards_red_home') or row.get('HR') or row.get('home_red')),
                cards_red_away=self._safe_int(row.get('cards_red_away') or row.get('AR') or row.get('away_red')),
                elo_home_pre=None,
                elo_away_pre=None,
                market_value_home=None,
                market_value_away=None,
                odds_home=self._safe_float(row.get('odds_home') or row.get('B365H') or row.get('PSH')),
                odds_draw=self._safe_float(row.get('odds_draw') or row.get('B365D') or row.get('PSD')),
                odds_away=self._safe_float(row.get('odds_away') or row.get('B365A') or row.get('PSA')),
                goal_times=str(row.get('goal_times') or row.get('GoalTimes') or row.get('goal_minutes') or ''),
                first_goal_time=self._safe_int(row.get('first_goal_time') or row.get('FirstGoalTime')),
                created_at=datetime.utcnow().isoformat(),
                updated_at=datetime.utcnow().isoformat()
            )
        except Exception as e:
            logger.error(f"Error normalizing row: {e}")
            return None

    @staticmethod
    def _safe_int(val) -> Optional[int]:
        try:
            return int(val) if pd.notna(val) else None
        except:
            return None

    @staticmethod
    def _safe_float(val) -> Optional[float]:
        try:
            return float(val) if pd.notna(val) else None
        except:
            return None

    @staticmethod
    def _league_to_country(league: str) -> str:
        mapping = {
            'Premier League': 'England', 'Championship': 'England',
            'La Liga': 'Spain', 'Segunda Division': 'Spain',
            'Bundesliga': 'Germany', '2. Bundesliga': 'Germany',
            'Serie A': 'Italy', 'Serie B': 'Italy',
            'Ligue 1': 'France', 'Ligue 2': 'France',
            'Eredivisie': 'Netherlands',
            'Primeira Liga': 'Portugal',
            'Super Lig': 'Turkey',
            'Super League Greece': 'Greece',
            'Brasileirao': 'Brazil',
            'MLS': 'USA',
            'Champions League': 'Europe',
            'Europa League': 'Europe',
            'Conference League': 'Europe'
        }
        for key, val in mapping.items():
            if key.lower() in league.lower():
                return val
        return 'Unknown'


class FootballDataCoUKIngestor:
    """Ingest historical data from football-data.co.uk"""

    def __init__(self, config: Dict):
        self.config = config
        self.base_url = config['base_url']
        self.leagues = config['leagues']['main'] + config['leagues']['extra']
        self.seasons = config['seasons']
        self.local_path = Path("data/raw/football-data.co.uk")

    def _season_codes(self) -> List[str]:
        start, end = map(int, self.seasons.split('-'))
        codes = []
        for year in range(start, end):
            codes.append(f"{year%100:02d}{(year+1)%100:02d}")
        return codes

    def download_season(self, league: str, season: str) -> Optional[Path]:
        self.local_path.mkdir(parents=True, exist_ok=True)
        file_name = f"{league}_{season}.csv"
        file_path = self.local_path / file_name

        if file_path.exists():
            logger.debug(f"Already exists: {file_name}")
            return file_path

        urls = [
            f"{self.base_url}/mmz4281/{season}/{league}.csv",
            f"{self.base_url}/mmz4281/{season}/{league.lower()}.csv",
        ]

        for url in urls:
            try:
                logger.info(f"Downloading {url}")
                resp = requests.get(url, timeout=30)
                if resp.status_code == 200 and len(resp.content) > 100:
                    file_path.write_bytes(resp.content)
                    logger.info(f"Downloaded: {file_name} ({len(resp.content)} bytes)")
                    return file_path
            except Exception as e:
                logger.debug(f"Failed {url}: {e}")

        logger.warning(f"Could not download {league} {season}")
        return None

    def ingest(self) -> List[MatchRecord]:
        matches = []
        seasons = self._season_codes()

        for league in self.leagues:
            for season in seasons:
                file_path = self.download_season(league, season)
                if not file_path:
                    continue

                try:
                    # Handle varying column counts across seasons
                    df = pd.read_csv(file_path, encoding='latin-1', on_bad_lines='skip')
                    logger.info(f"Processing {league} {season}: {len(df)} rows, {len(df.columns)} cols")

                    for _, row in df.iterrows():
                        match = self._normalize_row(row, league, season)
                        if match:
                            matches.append(match)
                except Exception as e:
                    logger.error(f"Error processing {file_path}: {e}")

        logger.info(f"football-data.co.uk: {len(matches)} matches ingested")
        return matches

    def _normalize_row(self, row: pd.Series, league: str, season: str) -> Optional[MatchRecord]:
        try:
            match_id_raw = f"fd_{league}_{row.get('HomeTeam', '')}_{row.get('AwayTeam', '')}_{row.get('Date', '')}"
            match_id = hashlib.md5(match_id_raw.encode()).hexdigest()[:16]

            date_str = str(row.get('Date', ''))
            try:
                parsed_date = pd.to_datetime(date_str, dayfirst=True).strftime('%Y-%m-%d')
            except:
                parsed_date = date_str

            home_score = self._safe_int(row.get('FTHG'))
            away_score = self._safe_int(row.get('FTAG'))
            ht_home = self._safe_int(row.get('HTHG'))
            ht_away = self._safe_int(row.get('HTAG'))

            result = str(row.get('FTR', '')).upper() or None

            return MatchRecord(
                match_id=match_id,
                source='football-data.co.uk',
                league=league,
                country=self._league_to_country(league),
                season=season,
                date=parsed_date,
                home_team=str(row.get('HomeTeam', '')),
                away_team=str(row.get('AwayTeam', '')),
                home_score=home_score,
                away_score=away_score,
                ht_home_score=ht_home,
                ht_away_score=ht_away,
                result=result,
                attendance=self._safe_int(row.get('Attendance')),
                referee=str(row.get('Referee', '')) or None,
                stadium=None,
                xG_home=None,
                xG_away=None,
                shots_home=self._safe_int(row.get('HS')),
                shots_away=self._safe_int(row.get('AS')),
                shots_on_target_home=self._safe_int(row.get('HST')),
                shots_on_target_away=self._safe_int(row.get('AST')),
                corners_home=self._safe_int(row.get('HC')),
                corners_away=self._safe_int(row.get('AC')),
                cards_yellow_home=self._safe_int(row.get('HY')),
                cards_yellow_away=self._safe_int(row.get('AY')),
                cards_red_home=self._safe_int(row.get('HR')),
                cards_red_away=self._safe_int(row.get('AR')),
                elo_home_pre=None,
                elo_away_pre=None,
                market_value_home=None,
                market_value_away=None,
                odds_home=self._safe_float(row.get('B365H') or row.get('PSH') or row.get('WHH')),
                odds_draw=self._safe_float(row.get('B365D') or row.get('PSD') or row.get('WHD')),
                odds_away=self._safe_float(row.get('B365A') or row.get('PSA') or row.get('WHA')),
                goal_times=None,
                first_goal_time=None,
                created_at=datetime.utcnow().isoformat(),
                updated_at=datetime.utcnow().isoformat()
            )
        except Exception as e:
            logger.error(f"Error normalizing FD row: {e}")
            return None

    @staticmethod
    def _safe_int(val) -> Optional[int]:
        try:
            return int(val) if pd.notna(val) else None
        except:
            return None

    @staticmethod
    def _safe_float(val) -> Optional[float]:
        try:
            return float(val) if pd.notna(val) else None
        except:
            return None

    @staticmethod
    def _league_to_country(league: str) -> str:
        mapping = {
            'E': 'England', 'SC': 'Scotland', 'D': 'Germany',
            'I': 'Italy', 'SP': 'Spain', 'F': 'France',
            'N': 'Netherlands', 'B': 'Belgium', 'P': 'Portugal',
            'T': 'Turkey', 'G': 'Greece', 'ARG': 'Argentina',
            'AUT': 'Austria', 'BRA': 'Brazil', 'CHN': 'China',
            'DEN': 'Denmark', 'FIN': 'Finland', 'IRL': 'Ireland',
            'JPN': 'Japan', 'MEX': 'Mexico', 'NOR': 'Norway',
            'POL': 'Poland', 'ROU': 'Romania', 'RUS': 'Russia',
            'SWE': 'Sweden', 'SWZ': 'Switzerland', 'USA': 'USA'
        }
        for key, val in mapping.items():
            if league.startswith(key):
                return val
        return 'Unknown'


class FootballChartsMCPIngestor:
    """Ingest live data via football-charts MCP server"""

    def __init__(self, config: Dict):
        self.config = config
        self.server_url = config['server_url']
        self.api_base = config['api_base']
        self.free_tier = config['free_tier']
        self.request_count = 0
        self.max_requests = self.free_tier['requests_per_day']

    def _make_request(self, endpoint: str, params: Dict = None) -> Optional[Dict]:
        if self.request_count >= self.max_requests:
            logger.warning(f"Rate limit reached: {self.max_requests} requests/day")
            return None

        try:
            url = f"{self.api_base}/{endpoint}"
            resp = requests.get(url, params=params, timeout=30)
            self.request_count += 1

            if resp.status_code == 200:
                return resp.json()
            else:
                logger.error(f"MCP request failed: {resp.status_code} - {resp.text}")
                return None
        except Exception as e:
            logger.error(f"MCP request error: {e}")
            return None

    def get_leagues(self) -> List[Dict]:
        return self._make_request("leagues") or []

    def get_matches(self, league_id: str, season: str = "2026-2027") -> List[Dict]:
        return self._make_request(f"leagues/{league_id}/matches", {"season": season}) or []

    def get_match_details(self, match_id: str) -> Optional[Dict]:
        return self._make_request(f"matches/{match_id}")

    def ingest(self, leagues: List[str] = None, season: str = "2026-2027") -> List[MatchRecord]:
        matches = []
        available_leagues = self.get_leagues()

        if leagues is None:
            leagues = [l['id'] for l in available_leagues[:20]]

        for league_id in leagues:
            if self.request_count >= self.max_requests:
                break

            league_matches = self.get_matches(league_id, season)
            for m in league_matches:
                if self.request_count >= self.max_requests:
                    break

                match = self._normalize_match(m, league_id, season)
                if match:
                    matches.append(match)

        logger.info(f"football-charts MCP: {len(matches)} matches ingested ({self.request_count} requests)")
        return matches

    def _normalize_match(self, m: Dict, league_id: str, season: str) -> Optional[MatchRecord]:
        try:
            match_id = f"fc_{m.get('id', '')}"

            return MatchRecord(
                match_id=hashlib.md5(match_id.encode()).hexdigest()[:16],
                source='football-charts',
                league=m.get('league_name', league_id),
                country=m.get('country', 'Unknown'),
                season=season.replace('-', '')[-4:],
                date=m.get('match_date', ''),
                home_team=m.get('home_team', ''),
                away_team=m.get('away_team', ''),
                home_score=m.get('home_goals'),
                away_score=m.get('away_goals'),
                ht_home_score=m.get('ht_home_goals'),
                ht_away_score=m.get('ht_away_goals'),
                result=m.get('result'),
                attendance=m.get('attendance'),
                referee=m.get('referee'),
                stadium=m.get('stadium'),
                xG_home=None,
                xG_away=None,
                shots_home=None,
                shots_away=None,
                shots_on_target_home=None,
                shots_on_target_away=None,
                corners_home=None,
                corners_away=None,
                cards_yellow_home=None,
                cards_yellow_away=None,
                cards_red_home=None,
                cards_red_away=None,
                elo_home_pre=None,
                elo_away_pre=None,
                market_value_home=None,
                market_value_away=None,
                odds_home=None,
                odds_draw=None,
                odds_away=None,
                goal_times=m.get('all_goal_times'),
                first_goal_time=m.get('first_goal_time'),
                created_at=datetime.utcnow().isoformat(),
                updated_at=datetime.utcnow().isoformat()
            )
        except Exception as e:
            logger.error(f"Error normalizing FC match: {e}")
            return None


class SoccerDataIngestor:
    """Enrich matches with xG, Elo, market values via soccerdata"""

    def __init__(self, config: Dict):
        self.config = config
        self.enabled = config['enabled'] and sd is not None
        self.sources = config['sources']

        if not self.enabled:
            logger.warning("soccerdata not installed. Run: pip install soccerdata")

    def enrich_matches(self, matches: List[MatchRecord]) -> List[MatchRecord]:
        if not self.enabled or not matches:
            return matches

        logger.info(f"Enriching {len(matches)} matches with soccerdata...")

        by_league_season = {}
        for m in matches:
            key = (m.league, m.season)
            if key not in by_league_season:
                by_league_season[key] = []
            by_league_season[key].append(m)

        enriched = []
        for (league, season), league_matches in by_league_season.items():
            try:
                enriched.extend(self._enrich_league_season(league, season, league_matches))
            except Exception as e:
                logger.error(f"Error enriching {league} {season}: {e}")
                enriched.extend(league_matches)

        return enriched

    def _enrich_league_season(self, league: str, season: str, matches: List[MatchRecord]) -> List[MatchRecord]:
        league_code = self._map_league(league)
        if not league_code:
            return matches

        try:
            if 'FBref' in self.sources:
                fbref = sd.FBref(leagues=league_code, seasons=season)
                match_stats = fbref.read_match_stats()
                matches = self._merge_xg(matches, match_stats)

            if 'Understat' in self.sources:
                understat = sd.Understat(leagues=league_code, seasons=season)
                understat_data = understat.read_match_stats()
                matches = self._merge_understat(matches, understat_data)

            if 'ClubElo' in self.sources:
                elo = sd.ClubElo()
                elo_data = elo.read_ratings()
                matches = self._merge_elo(matches, elo_data)

        except Exception as e:
            logger.error(f"soccerdata fetch error for {league}: {e}")

        return matches

    def _merge_xg(self, matches: List[MatchRecord], stats: pd.DataFrame) -> List[MatchRecord]:
        if stats.empty:
            return matches

        xg_lookup = {}
        for _, row in stats.iterrows():
            key = (str(row.get('home_team', '')).lower().strip(),
                   str(row.get('away_team', '')).lower().strip(),
                   str(row.get('date', ''))[:10])
            xg_lookup[key] = {
                'xG_home': row.get('home_xG'),
                'xG_away': row.get('away_xG'),
                'shots_home': row.get('home_shots'),
                'shots_away': row.get('away_shots'),
                'shots_on_target_home': row.get('home_shots_on_target'),
                'shots_on_target_away': row.get('away_shots_on_target'),
            }

        for m in matches:
            key = (m.home_team.lower().strip(), m.away_team.lower().strip(), m.date)
            if key in xg_lookup:
                data = xg_lookup[key]
                m.xG_home = data.get('xG_home', m.xG_home)
                m.xG_away = data.get('xG_away', m.xG_away)
                m.shots_home = data.get('shots_home', m.shots_home)
                m.shots_away = data.get('shots_away', m.shots_away)
                m.shots_on_target_home = data.get('shots_on_target_home', m.shots_on_target_home)
                m.shots_on_target_away = data.get('shots_on_target_away', m.shots_on_target_away)

        return matches

    def _merge_understat(self, matches: List[MatchRecord], stats: pd.DataFrame) -> List[MatchRecord]:
        return matches

    def _merge_elo(self, matches: List[MatchRecord], elo_data: pd.DataFrame) -> List[MatchRecord]:
        if elo_data.empty:
            return matches

        elo_lookup = {}
        for _, row in elo_data.iterrows():
            team = str(row.get('team', '')).lower().strip()
            elo_lookup[team] = row.get('elo')

        for m in matches:
            home_key = m.home_team.lower().strip()
            away_key = m.away_team.lower().strip()
            if home_key in elo_lookup:
                m.elo_home_pre = elo_lookup[home_key]
            if away_key in elo_lookup:
                m.elo_away_pre = elo_lookup[away_key]

        return matches

    def _map_league(self, league: str) -> Optional[str]:
        # Direct mapping for open-matchday codes
        code_mapping = {
            'ENG_1_premier-league': 'ENG-Premier League',
            'ENG_2_championship': 'ENG-Championship',
            'ENG_3_league-one': 'ENG-League One',
            'ENG_4_league-two': 'ENG-League Two',
            'ESP_1_la-liga': 'ESP-La Liga',
            'ESP_2_segunda-division': 'ESP-Segunda Division',
            'GER_1_bundesliga': 'GER-Bundesliga',
            'GER_2_2-bundesliga': 'GER-2. Bundesliga',
            'ITA_1_serie-a': 'ITA-Serie A',
            'ITA_2_serie-b': 'ITA-Serie B',
            'FRA_1_ligue-1': 'FRA-Ligue 1',
            'FRA_2_ligue-2': 'FRA-Ligue 2',
            'NED_1_eredivisie': 'NED-Eredivisie',
            'POR_1_primeira-liga': 'POR-Primeira Liga',
            'TUR_1_super-lig': 'TUR-Super Lig',
            'SCO_1_premiership': 'SCO-Premiership',
            'BEL_1_pro-league': 'BEL-Pro League',
            'AUT_1_bundesliga': 'AUT-Bundesliga',
            'DEN_1_superliga': 'DEN-Superliga',
            'SWE_1_allsvenskan': 'SWE-Allsvenskan',
            'NOR_1_eliteserien': 'NOR-Eliteserien',
            'POL_1_ekstraklasa': 'POL-Ekstraklasa',
            'CZE_1_chance-liga': 'CZE-First League',
            'GRE_1_super-league': 'GRE-Super League',
            'USA_1_mls': 'USA-MLS',
            'MEX_1_liga-mx': 'MEX-Liga MX',
            'BRA_1_serie-a': 'BRA-Serie A',
            'ARG_1_liga-profesional': 'ARG-Primera Division',
            'JPN_1_j1-league': 'JPN-J1 League',
            'CHN_1_super-league': 'CHN-Super League',
            'UEFA_1_champions-league': 'INT-Champions League',
            'UEFA_1_europa-league': 'INT-Europa League',
            'UEFA_1_conference-league': 'INT-Europa Conference League',
        }

        if league in code_mapping:
            return code_mapping[league]

        # Fallback: try fuzzy matching on common names
        name_mapping = {
            'Premier League': 'ENG-Premier League',
            'La Liga': 'ESP-La Liga',
            'Bundesliga': 'GER-Bundesliga',
            'Serie A': 'ITA-Serie A',
            'Ligue 1': 'FRA-Ligue 1',
            'Eredivisie': 'NED-Eredivisie',
            'Primeira Liga': 'POR-Primeira Liga',
            'Super Lig': 'TUR-Super Lig',
            'Championship': 'ENG-Championship',
            'Serie B': 'ITA-Serie B',
            'Segunda Division': 'ESP-Segunda Division',
            '2. Bundesliga': 'GER-2. Bundesliga',
            'Ligue 2': 'FRA-Ligue 2',
            'Champions League': 'INT-Champions League',
            'Europa League': 'INT-Europa League',
        }
        for key, val in name_mapping.items():
            if key.lower() in league.lower():
                return val
        return None


class DataStore:
    """Store normalized data to Parquet/SQLite"""

    def __init__(self, output_dir: str = "data/processed"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def save_matches(self, matches: List[MatchRecord], format: str = "parquet"):
        if not matches:
            logger.warning("No matches to save")
            return

        df = pd.DataFrame([asdict(m) for m in matches])
        df = df.drop_duplicates(subset=['match_id'], keep='last')
        df['date'] = pd.to_datetime(df['date'], errors='coerce')
        df = df.sort_values('date')

        timestamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')

        if format in ('parquet', 'both'):
            parquet_path = self.output_dir / f"matches_{timestamp}.parquet"
            df.to_parquet(parquet_path, index=False)
            logger.info(f"Saved {len(df)} matches to {parquet_path}")

        if format in ('csv', 'both'):
            csv_path = self.output_dir / f"matches_{timestamp}.csv"
            df.to_csv(csv_path, index=False)
            logger.info(f"Saved {len(df)} matches to {csv_path}")

        latest_parquet = self.output_dir / "matches_latest.parquet"
        latest_csv = self.output_dir / "matches_latest.csv"

        if format in ('parquet', 'both'):
            df.to_parquet(latest_parquet, index=False)
        if format in ('csv', 'both'):
            df.to_csv(latest_csv, index=False)

        return df


class Pipeline:
    """Main pipeline orchestrating all ingestors"""

    def __init__(self, config_path: str = "config/sources.yaml"):
        self.config_loader = ConfigLoader(config_path)
        self.config = self.config_loader.config

        self.open_matchday = OpenMatchdayIngestor(self.config['open_matchday'])
        self.football_data = FootballDataCoUKIngestor(self.config['football_data_co_uk'])
        self.football_charts = FootballChartsMCPIngestor(self.config['football_charts_mcp'])
        self.soccerdata = SoccerDataIngestor(self.config['soccerdata'])
        self.store = DataStore()

    def run(self, sources: List[str] = None, enrich: bool = True) -> pd.DataFrame:
        if sources is None:
            sources = ['open_matchday', 'football_data_co_uk', 'football_charts_mcp']

        all_matches = []

        if 'open_matchday' in sources and self.config['open_matchday']['enabled']:
            logger.info("=== Ingesting open-matchday ===")
            all_matches.extend(self.open_matchday.ingest())

        if 'football_data_co_uk' in sources and self.config['football_data_co_uk']['enabled']:
            logger.info("=== Ingesting football-data.co.uk ===")
            all_matches.extend(self.football_data.ingest())

        if 'football_charts_mcp' in sources and self.config['football_charts_mcp']['enabled']:
            logger.info("=== Ingesting football-charts MCP ===")
            all_matches.extend(self.football_charts.ingest())

        logger.info(f"Total matches before enrichment: {len(all_matches)}")

        if enrich and self.config['soccerdata']['enabled']:
            logger.info("=== Enriching with soccerdata ===")
            all_matches = self.soccerdata.enrich_matches(all_matches)

        df = self.store.save_matches(all_matches, format="both")

        logger.info(f"Pipeline complete: {len(df)} unique matches stored")
        return df


def main():
    import argparse

    parser = argparse.ArgumentParser(description='Football Data Pipeline')
    parser.add_argument('--sources', nargs='+',
                       choices=['open_matchday', 'football_data_co_uk', 'football_charts_mcp'],
                       default=['open_matchday', 'football_data_co_uk', 'football_charts_mcp'])
    parser.add_argument('--no-enrich', action='store_true', help='Skip soccerdata enrichment')
    parser.add_argument('--config', default='config/sources.yaml', help='Config file path')
    parser.add_argument('--format', choices=['parquet', 'csv', 'both'], default='both')
    parser.add_argument('--no-db', action='store_true', help='Skip database update')
    parser.add_argument('--db-engine', choices=['duckdb', 'sqlite'], default='duckdb')

    args = parser.parse_args()

    Path('logs').mkdir(exist_ok=True)

    pipeline = Pipeline(args.config)
    df = pipeline.run(sources=args.sources, enrich=not args.no_enrich)

    # Update database
    if not args.no_db:
        try:
            from database import init_database, DatabaseManager
            db = DatabaseManager(prefer_duckdb=(args.db_engine == 'duckdb'))
            db.create_tables_from_schema()
            db.insert_matches(df)
            logger.info(f"Database updated with {len(df)} matches")
        except Exception as e:
            logger.error(f"Database update failed: {e}")

    print(f"\n[OK] Pipeline complete!")
    print(f"   Matches: {len(df)}")
    print(f"   Sources: {df['source'].value_counts().to_dict()}")
    print(f"   Leagues: {df['league'].nunique()}")
    print(f"   Date range: {df['date'].min()} to {df['date'].max()}")
    print(f"   Output: data/processed/matches_latest.parquet/.csv")


if __name__ == '__main__':
    main()