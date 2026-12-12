#!/usr/bin/env python3
"""
Tests for Football Data Pipeline
Run: pytest tests/ -v
"""

import pytest
import pandas as pd
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ingest import (
    MatchRecord,
    ConfigLoader,
    OpenMatchdayIngestor,
    FootballDataCoUKIngestor,
    FootballChartsMCPIngestor,
    SoccerDataIngestor,
    DataStore,
    Pipeline,
)


class TestConfigLoader:
    def test_load_sources_yaml(self):
        config = ConfigLoader("config/sources.yaml")
        assert config.config is not None
        assert 'open_matchday' in config.config
        assert 'football_data_co_uk' in config.config
        assert 'football_charts_mcp' in config.config
        assert 'soccerdata' in config.config

    def test_source_structure(self):
        config = ConfigLoader("config/sources.yaml")
        om = config.get_source('open_matchday')
        assert om['enabled'] is True
        assert om['leagues_count'] == 75
        assert 'repo_url' in om


class TestMatchRecord:
    def test_match_record_creation(self):
        match = MatchRecord(
            match_id="test123", source="test", league="Premier League", country="England",
            season="2627", date="2026-08-15", home_team="Arsenal", away_team="Chelsea",
            home_score=2, away_score=1, ht_home_score=1, ht_away_score=0,
            result="H", attendance=60000, referee="Mike Dean", stadium="Emirates",
            xG_home=1.8, xG_away=0.9, shots_home=15, shots_away=8,
            shots_on_target_home=6, shots_on_target_away=3,
            corners_home=7, corners_away=4,
            cards_yellow_home=2, cards_yellow_away=3,
            cards_red_home=0, cards_red_away=0,
            elo_home_pre=1950.5, elo_away_pre=1880.2,
            market_value_home=850.0, market_value_away=720.0,
            odds_home=2.1, odds_draw=3.4, odds_away=3.8,
            goal_times="12,45,67", first_goal_time=12,
            created_at="2026-01-01T00:00:00", updated_at="2026-01-01T00:00:00"
        )
        assert match.match_id == "test123"
        assert match.home_team == "Arsenal"
        assert match.result == "H"

    def test_match_record_to_dict(self):
        match = MatchRecord(
            match_id="test123", source="test", league="PL", country="England",
            season="2627", date="2026-08-15", home_team="A", away_team="B",
            home_score=1, away_score=0, ht_home_score=0, ht_away_score=0,
            result="H", attendance=None, referee=None, stadium=None,
            xG_home=None, xG_away=None, shots_home=None, shots_away=None,
            shots_on_target_home=None, shots_on_target_away=None,
            corners_home=None, corners_away=None,
            cards_yellow_home=None, cards_yellow_away=None,
            cards_red_home=None, cards_red_away=None,
            elo_home_pre=None, elo_away_pre=None,
            market_value_home=None, market_value_away=None,
            odds_home=None, odds_draw=None, odds_away=None,
            goal_times=None, first_goal_time=None,
            created_at="2026-01-01T00:00:00", updated_at="2026-01-01T00:00:00"
        )
        d = match.__dict__
        assert d['match_id'] == "test123"
        assert 'home_team' in d


class TestOpenMatchdayIngestor:
    @pytest.fixture
    def om_config(self):
        return {
            'repo_url': 'https://github.com/test/test.git',
            'local_path': 'data/raw/test',
            'branch': 'master',
            'season': '2026-2027',
            'files': ['results_2627.csv']
        }

    def test_league_to_country_mapping(self, om_config):
        ingestor = OpenMatchdayIngestor(om_config)
        assert ingestor._league_to_country("Premier League") == "England"
        assert ingestor._league_to_country("La Liga") == "Spain"
        assert ingestor._league_to_country("Bundesliga") == "Germany"
        assert ingestor._league_to_country("Serie A") == "Italy"
        assert ingestor._league_to_country("Ligue 1") == "France"
        assert ingestor._league_to_country("Unknown League") == "Unknown"

    def test_safe_int_float(self, om_config):
        ingestor = OpenMatchdayIngestor(om_config)
        assert ingestor._safe_int("123") == 123
        assert ingestor._safe_int("abc") is None
        assert ingestor._safe_int(None) is None
        assert ingestor._safe_float("1.5") == 1.5
        assert ingestor._safe_float("abc") is None


class TestFootballDataCoUKIngestor:
    @pytest.fixture
    def fd_config(self):
        return {
            'base_url': 'https://www.football-data.co.uk',
            'leagues': {'main': [], 'extra': []},
            'seasons': '2020-2027'
        }

    def test_season_codes(self, fd_config):
        ingestor = FootballDataCoUKIngestor(fd_config)
        codes = ingestor._season_codes()
        assert '2021' in codes
        assert '2627' in codes

    def test_league_to_country(self, fd_config):
        ingestor = FootballDataCoUKIngestor(fd_config)
        assert ingestor._league_to_country("E0") == "England"
        assert ingestor._league_to_country("D1") == "Germany"
        assert ingestor._league_to_country("SP1") == "Spain"
        assert ingestor._league_to_country("ARG") == "Argentina"


class TestSoccerDataIngestor:
    def test_league_mapping(self):
        ingestor = SoccerDataIngestor({'enabled': False, 'sources': []})
        assert ingestor._map_league("Premier League") == "ENG-Premier League"
        assert ingestor._map_league("La Liga") == "ESP-La Liga"
        assert ingestor._map_league("Bundesliga") == "GER-Bundesliga"
        assert ingestor._map_league("Serie A") == "ITA-Serie A"
        assert ingestor._map_league("Ligue 1") == "FRA-Ligue 1"
        assert ingestor._map_league("Unknown League") is None


class TestDataStore:
    def test_save_matches_parquet(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = DataStore(tmpdir)
            matches = [
                MatchRecord(
                    match_id="m1", source="test", league="PL", country="England",
                    season="2627", date="2026-08-15", home_team="A", away_team="B",
                    home_score=1, away_score=0, ht_home_score=0, ht_away_score=0,
                    result="H", attendance=50000, referee="Ref", stadium="Stadium",
                    xG_home=1.2, xG_away=0.8, shots_home=10, shots_away=5,
                    shots_on_target_home=4, shots_on_target_away=2,
                    corners_home=5, corners_away=3,
                    cards_yellow_home=1, cards_yellow_away=2,
                    cards_red_home=0, cards_red_away=0,
                    elo_home_pre=1900, elo_away_pre=1850,
                    market_value_home=500, market_value_away=400,
                    odds_home=2.0, odds_draw=3.5, odds_away=4.0,
                    goal_times="23", first_goal_time=23,
                    created_at="2026-01-01T00:00:00", updated_at="2026-01-01T00:00:00"
                )
            ]
            df = store.save_matches(matches, format="parquet")
            assert df is not None
            assert len(df) == 1
            assert df.iloc[0]['match_id'] == "m1"

    def test_deduplication(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = DataStore(tmpdir)
            matches = [
                MatchRecord(
                    match_id="m1", source="test", league="PL", country="England",
                    season="2627", date="2026-08-15", home_team="A", away_team="B",
                    home_score=1, away_score=0, ht_home_score=0, ht_away_score=0,
                    result="H", attendance=None, referee=None, stadium=None,
                    xG_home=None, xG_away=None, shots_home=None, shots_away=None,
                    shots_on_target_home=None, shots_on_target_away=None,
                    corners_home=None, corners_away=None,
                    cards_yellow_home=None, cards_yellow_away=None,
                    cards_red_home=None, cards_red_away=None,
                    elo_home_pre=None, elo_away_pre=None,
                    market_value_home=None, market_value_away=None,
                    odds_home=None, odds_draw=None, odds_away=None,
                    goal_times=None, first_goal_time=None,
                    created_at="2026-01-01T00:00:00", updated_at="2026-01-01T00:00:00"
                ),
                MatchRecord(
                    match_id="m1", source="test", league="PL", country="England",
                    season="2627", date="2026-08-15", home_team="A", away_team="B",
                    home_score=2, away_score=1, ht_home_score=1, ht_away_score=0,
                    result="H", attendance=None, referee=None, stadium=None,
                    xG_home=None, xG_away=None, shots_home=None, shots_away=None,
                    shots_on_target_home=None, shots_on_target_away=None,
                    corners_home=None, corners_away=None,
                    cards_yellow_home=None, cards_yellow_away=None,
                    cards_red_home=None, cards_red_away=None,
                    elo_home_pre=None, elo_away_pre=None,
                    market_value_home=None, market_value_away=None,
                    odds_home=None, odds_draw=None, odds_away=None,
                    goal_times=None, first_goal_time=None,
                    created_at="2026-01-01T00:00:00", updated_at="2026-01-01T00:00:00"
                )
            ]
            df = store.save_matches(matches, format="parquet")
            assert len(df) == 1
            assert df.iloc[0]['home_score'] == 2


class TestPipelineIntegration:
    def test_pipeline_initialization(self):
        pipeline = Pipeline("config/sources.yaml")
        assert pipeline.open_matchday is not None
        assert pipeline.football_data is not None
        assert pipeline.football_charts is not None
        assert pipeline.soccerdata is not None
        assert pipeline.store is not None

    def test_config_has_output_schema(self):
        config = ConfigLoader("config/sources.yaml")
        assert 'output_schema' in config.config
        assert 'matches' in config.config['output_schema']
        assert 'teams' in config.config['output_schema']
        assert 'leagues' in config.config['output_schema']


@pytest.fixture
def sample_match():
    return MatchRecord(
        match_id="test123", source="test", league="PL", country="England",
        season="2627", date="2026-08-15", home_team="Arsenal", away_team="Chelsea",
        home_score=2, away_score=1, ht_home_score=1, ht_away_score=0,
        result="H", attendance=60000, referee="Mike Dean", stadium="Emirates",
        xG_home=1.8, xG_away=0.9, shots_home=15, shots_away=8,
        shots_on_target_home=6, shots_on_target_away=3,
        corners_home=7, corners_away=4,
        cards_yellow_home=2, cards_yellow_away=3,
        cards_red_home=0, cards_red_away=0,
        elo_home_pre=1950.5, elo_away_pre=1880.2,
        market_value_home=850.0, market_value_away=720.0,
        odds_home=2.1, odds_draw=3.4, odds_away=3.8,
        goal_times="12,45,67", first_goal_time=12,
        created_at="2026-01-01T00:00:00", updated_at="2026-01-01T00:00:00"
    )


def test_sample_match_fixture(sample_match):
    assert sample_match.home_team == "Arsenal"
    assert sample_match.xG_home == 1.8


if __name__ == "__main__":
    pytest.main([__file__, "-v"])