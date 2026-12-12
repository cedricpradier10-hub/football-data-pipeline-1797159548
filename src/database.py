#!/usr/bin/env python3
"""
Football Data Pipeline - Database Layer (DuckDB/SQLite)
Fast SQL queries on Parquet/CSV data with persistent storage
"""

import os
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional, Union
from datetime import datetime
from dataclasses import dataclass
import pandas as pd

logger = logging.getLogger(__name__)

try:
    import duckdb
    DUCKDB_AVAILABLE = True
except ImportError:
    DUCKDB_AVAILABLE = False
    logger.warning("DuckDB not installed. Run: pip install duckdb")

try:
    import sqlite3
    SQLITE_AVAILABLE = True
except ImportError:
    SQLITE_AVAILABLE = False


@dataclass
class QueryResult:
    data: pd.DataFrame
    sql: str
    execution_time_ms: float
    row_count: int


class DatabaseManager:
    """Unified interface for DuckDB and SQLite"""

    def __init__(self, db_path: str = "data/processed/football.duckdb", prefer_duckdb: bool = True):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.prefer_duckdb = prefer_duckdb
        self.conn = None
        self.engine = None
        self._connect()

    def _connect(self):
        if self.prefer_duckdb and DUCKDB_AVAILABLE:
            try:
                self.conn = duckdb.connect(str(self.db_path))
                self.engine = "duckdb"
                logger.info(f"Connected to DuckDB: {self.db_path}")
                return
            except Exception as e:
                logger.warning(f"DuckDB connection failed: {e}, falling back to SQLite")

        if SQLITE_AVAILABLE:
            self.conn = sqlite3.connect(str(self.db_path).replace('.duckdb', '.sqlite'))
            self.engine = "sqlite"
            logger.info(f"Connected to SQLite: {self.db_path}")
        else:
            raise RuntimeError("No database engine available. Install duckdb or use SQLite.")

    def close(self):
        if self.conn:
            self.conn.close()
            self.conn = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def execute(self, sql: str, params: tuple = None) -> QueryResult:
        start = datetime.now()
        try:
            if self.engine == "duckdb":
                if params:
                    result = self.conn.execute(sql, params).fetchdf()
                else:
                    result = self.conn.execute(sql).fetchdf()
            else:
                cursor = self.conn.cursor()
                if params:
                    cursor.execute(sql, params)
                else:
                    cursor.execute(sql)
                columns = [desc[0] for desc in cursor.description] if cursor.description else []
                result = pd.DataFrame(cursor.fetchall(), columns=columns)

            elapsed = (datetime.now() - start).total_seconds() * 1000
            return QueryResult(
                data=result,
                sql=sql,
                execution_time_ms=elapsed,
                row_count=len(result)
            )
        except Exception as e:
            logger.error(f"Query failed: {e}\nSQL: {sql}")
            raise

    def register_parquet(self, table_name: str, parquet_path: Union[str, Path]):
        parquet_path = Path(parquet_path)
        if not parquet_path.exists():
            raise FileNotFoundError(f"Parquet not found: {parquet_path}")

        if self.engine == "duckdb":
            self.conn.execute(f"""
                CREATE OR REPLACE VIEW {table_name} AS
                SELECT * FROM read_parquet('{parquet_path}')
            """)
            logger.info(f"Registered Parquet view: {table_name} <- {parquet_path}")
        else:
            df = pd.read_parquet(parquet_path)
            df.to_sql(table_name, self.conn, if_exists='replace', index=False)
            logger.info(f"Imported Parquet to SQLite table: {table_name} ({len(df)} rows)")

    def create_tables_from_schema(self):
        if self.engine == "duckdb":
            # Create table directly from latest parquet (handles all types natively)
            parquet_path = 'data/processed/matches_latest.parquet'
            import os
            if os.path.exists(parquet_path):
                self.conn.execute("DROP TABLE IF EXISTS matches")
                self.conn.execute(f"CREATE TABLE matches AS SELECT * FROM read_parquet('{parquet_path}')")
                logger.info(f"Created matches table from {parquet_path}")
            else:
                # Fallback: create empty table with schema
                self.conn.execute("""
                    CREATE TABLE IF NOT EXISTS matches (
                        match_id VARCHAR PRIMARY KEY, source VARCHAR, league VARCHAR,
                        country VARCHAR, season VARCHAR, date DATE,
                        home_team VARCHAR, away_team VARCHAR,
                        home_score INTEGER, away_score INTEGER,
                        ht_home_score INTEGER, ht_away_score INTEGER,
                        result VARCHAR, attendance INTEGER, referee VARCHAR, stadium VARCHAR,
                        xG_home DOUBLE, xG_away DOUBLE,
                        shots_home INTEGER, shots_away INTEGER,
                        shots_on_target_home INTEGER, shots_on_target_away INTEGER,
                        corners_home INTEGER, corners_away INTEGER,
                        cards_yellow_home INTEGER, cards_yellow_away INTEGER,
                        cards_red_home INTEGER, cards_red_away INTEGER,
                        elo_home_pre DOUBLE, elo_away_pre DOUBLE,
                        market_value_home DOUBLE, market_value_away DOUBLE,
                        odds_home DOUBLE, odds_draw DOUBLE, odds_away DOUBLE,
                        goal_times VARCHAR, first_goal_time INTEGER,
                        created_at VARCHAR, updated_at VARCHAR
                    )
                """)
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_date ON matches(date)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_league ON matches(league)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_teams ON matches(home_team, away_team)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_season ON matches(season)")
        else:
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS matches (
                    match_id TEXT PRIMARY KEY,
                    source TEXT, league TEXT, country TEXT, season TEXT, date DATE,
                    home_team TEXT, away_team TEXT,
                    home_score INTEGER, away_score INTEGER,
                    ht_home_score INTEGER, ht_away_score INTEGER,
                    result TEXT, attendance INTEGER, referee TEXT, stadium TEXT,
                    xG_home REAL, xG_away REAL,
                    shots_home INTEGER, shots_away INTEGER,
                    shots_on_target_home INTEGER, shots_on_target_away INTEGER,
                    corners_home INTEGER, corners_away INTEGER,
                    cards_yellow_home INTEGER, cards_yellow_away INTEGER,
                    cards_red_home INTEGER, cards_red_away INTEGER,
                    elo_home_pre REAL, elo_away_pre REAL,
                    market_value_home REAL, market_value_away REAL,
                    odds_home REAL, odds_draw REAL, odds_away REAL,
                    goal_times TEXT, first_goal_time INTEGER,
                    created_at TEXT, updated_at TEXT
                )
            """)
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_date ON matches(date)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_league ON matches(league)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_matches_teams ON matches(home_team, away_team)")

    def insert_matches(self, df: pd.DataFrame, table: str = "matches"):
        if self.engine == "duckdb":
            # Ensure proper types before inserting
            df = df.copy()

            # Handle attendance (often all NaN in football-data.co.uk)
            if 'attendance' in df.columns:
                df['attendance'] = pd.to_numeric(df['attendance'], errors='coerce')
                df['attendance'] = df['attendance'].fillna(0).astype('int64')

            # Handle other numeric columns
            int_cols = ['home_score', 'away_score', 'ht_home_score', 'ht_away_score',
                        'shots_home', 'shots_away', 'shots_on_target_home',
                        'shots_on_target_away', 'corners_home', 'corners_away',
                        'cards_yellow_home', 'cards_yellow_away', 'cards_red_home',
                        'cards_red_away', 'first_goal_time']
            for col in int_cols:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
                    df[col] = df[col].fillna(0).astype('int64')

            float_cols = ['xG_home', 'xG_away', 'elo_home_pre', 'elo_away_pre',
                          'market_value_home', 'market_value_away',
                          'odds_home', 'odds_draw', 'odds_away']
            for col in float_cols:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
                    df[col] = df[col].astype('float64')

            # Best approach: write to parquet, then use DuckDB's read_parquet
            import tempfile
            import os
            with tempfile.NamedTemporaryFile(suffix='.parquet', delete=False) as f:
                temp_path = f.name
            try:
                # Write the CONVERTED dataframe to parquet
                df.to_parquet(temp_path, index=False)
                # Delete existing
                match_ids = tuple(df['match_id'].tolist())
                if len(match_ids) == 1:
                    self.conn.execute(f"DELETE FROM {table} WHERE match_id = ?", (match_ids[0],))
                else:
                    placeholders = ','.join(['?'] * len(match_ids))
                    self.conn.execute(f"DELETE FROM {table} WHERE match_id IN ({placeholders})", match_ids)
                # Insert from parquet (handles all types natively)
                self.conn.execute(f"INSERT INTO {table} BY NAME SELECT * FROM read_parquet('{temp_path}')")
            finally:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
        else:
            df.to_sql(table, self.conn, if_exists='append', index=False)

    def _get_table_columns(self, table: str) -> List[str]:
        """Get column names for a table"""
        try:
            result = self.conn.execute(f"DESCRIBE {table}").fetchdf()
            return result['column_name'].tolist()
        except:
            return []

    def get_match(self, match_id: str) -> QueryResult:
        return self.execute("SELECT * FROM matches WHERE match_id = ?", (match_id,))

    def get_team_matches(self, team: str, season: str = None, limit: int = 50) -> QueryResult:
        sql = "SELECT * FROM matches WHERE (home_team = ? OR away_team = ?)"
        params = [team, team]
        if season:
            sql += " AND season = ?"
            params.append(season)
        sql += " ORDER BY date DESC LIMIT ?"
        params.append(limit)
        return self.execute(sql, tuple(params))

    def get_league_table(self, league: str, season: str) -> QueryResult:
        sql = """
            WITH team_stats AS (
                SELECT home_team as team, COUNT(*) as played,
                    SUM(CASE WHEN result = 'H' THEN 1 ELSE 0 END) as wins,
                    SUM(CASE WHEN result = 'D' THEN 1 ELSE 0 END) as draws,
                    SUM(CASE WHEN result = 'A' THEN 1 ELSE 0 END) as losses,
                    SUM(home_score) as gf, SUM(away_score) as ga,
                    SUM(home_score) - SUM(away_score) as gd,
                    SUM(CASE WHEN result = 'H' THEN 3 WHEN result = 'D' THEN 1 ELSE 0 END) as points
                FROM matches WHERE league = ? AND season = ? AND home_score IS NOT NULL
                GROUP BY home_team
                UNION ALL
                SELECT away_team as team, COUNT(*) as played,
                    SUM(CASE WHEN result = 'A' THEN 1 ELSE 0 END) as wins,
                    SUM(CASE WHEN result = 'D' THEN 1 ELSE 0 END) as draws,
                    SUM(CASE WHEN result = 'H' THEN 1 ELSE 0 END) as losses,
                    SUM(away_score) as gf, SUM(home_score) as ga,
                    SUM(away_score) - SUM(home_score) as gd,
                    SUM(CASE WHEN result = 'A' THEN 3 WHEN result = 'D' THEN 1 ELSE 0 END) as points
                FROM matches WHERE league = ? AND season = ? AND away_score IS NOT NULL
                GROUP BY away_team
            )
            SELECT team, SUM(played) as played, SUM(wins) as wins, SUM(draws) as draws,
                   SUM(losses) as losses, SUM(gf) as gf, SUM(ga) as ga, SUM(gd) as gd,
                   SUM(points) as points
            FROM team_stats GROUP BY team
            ORDER BY points DESC, gd DESC, gf DESC
        """
        return self.execute(sql, (league, season, league, season))

    def get_xg_analysis(self, league: str = None, season: str = None, min_matches: int = 5) -> QueryResult:
        where_clauses = ["xG_home IS NOT NULL", "xG_away IS NOT NULL", "home_score IS NOT NULL"]
        params = []
        if league:
            where_clauses.append("league = ?"); params.append(league)
        if season:
            where_clauses.append("season = ?"); params.append(season)
        where_sql = " AND ".join(where_clauses)

        sql = f"""
            WITH team_xg AS (
                SELECT home_team as team, AVG(xG_home) as avg_xg_for, AVG(home_score) as avg_goals_for,
                       AVG(xG_away) as avg_xg_against, AVG(away_score) as avg_goals_against, COUNT(*) as matches
                FROM matches WHERE {where_sql} GROUP BY home_team
                UNION ALL
                SELECT away_team as team, AVG(xG_away) as avg_xg_for, AVG(away_score) as avg_goals_for,
                       AVG(xG_home) as avg_xg_against, AVG(home_score) as avg_goals_against, COUNT(*) as matches
                FROM matches WHERE {where_sql} GROUP BY away_team
            )
            SELECT team, SUM(matches) as matches,
                   ROUND(AVG(avg_xg_for), 2) as xg_per_match,
                   ROUND(AVG(avg_goals_for), 2) as goals_per_match,
                   ROUND(AVG(avg_xg_against), 2) as xga_per_match,
                   ROUND(AVG(avg_goals_against), 2) as ga_per_match,
                   ROUND(AVG(avg_goals_for) - AVG(avg_xg_for), 2) as xg_overperformance,
                   ROUND(AVG(avg_goals_against) - AVG(avg_xg_against), 2) as xga_overperformance
            FROM team_xg GROUP BY team HAVING SUM(matches) >= ?
            ORDER BY xg_overperformance DESC
        """
        params.append(min_matches)
        return self.execute(sql, tuple(params))

    def get_value_bets(self, min_edge: float = 0.05, league: str = None, season: str = None) -> QueryResult:
        where_clauses = ["odds_home IS NOT NULL", "odds_draw IS NOT NULL", "odds_away IS NOT NULL",
                         "xG_home IS NOT NULL", "xG_away IS NOT NULL"]
        params = []
        if league:
            where_clauses.append("league = ?"); params.append(league)
        if season:
            where_clauses.append("season = ?"); params.append(season)
        where_sql = " AND ".join(where_clauses)

        sql = f"""
            SELECT match_id, date, league, home_team, away_team,
                   home_score, away_score, result, xG_home, xG_away,
                   odds_home, odds_draw, odds_away
            FROM matches WHERE {where_sql} ORDER BY date DESC LIMIT 1000
        """
        result = self.execute(sql, tuple(params))

        if len(result.data) > 0:
            df = result.data.copy()
            value_bets = []
            from math import exp, factorial

            for _, row in df.iterrows():
                xg_h, xg_a = row['xG_home'], row['xG_away']
                probs = {'H': 0, 'D': 0, 'A': 0}
                for hg in range(6):
                    for ag in range(6):
                        p = exp(-xg_h) * xg_h**hg / factorial(hg) * exp(-xg_a) * xg_a**ag / factorial(ag)
                        if hg > ag: probs['H'] += p
                        elif hg == ag: probs['D'] += p
                        else: probs['A'] += p

                implied = {'H': 1.0 / row['odds_home'] * 1.05, 'D': 1.0 / row['odds_draw'] * 1.05,
                           'A': 1.0 / row['odds_away'] * 1.05}

                for outcome in ['H', 'D', 'A']:
                    edge = probs[outcome] - implied[outcome]
                    if edge >= min_edge:
                        value_bets.append({
                            'match_id': row['match_id'], 'date': row['date'], 'league': row['league'],
                            'match': f"{row['home_team']} vs {row['away_team']}", 'outcome': outcome,
                            'model_prob': round(probs[outcome], 3), 'implied_prob': round(implied[outcome], 3),
                            'edge': round(edge, 3),
                            'fair_odds': round(1.0 / probs[outcome], 2) if probs[outcome] > 0 else None,
                            'book_odds': row[f'odds_{outcome.lower()}']
                        })

            return QueryResult(
                data=pd.DataFrame(value_bets), sql=sql + " [post-processed]",
                execution_time_ms=result.execution_time_ms, row_count=len(value_bets)
            )
        return result

    def get_elo_trends(self, team: str = None, league: str = None, season: str = None) -> QueryResult:
        where_clauses = ["elo_home_pre IS NOT NULL", "elo_away_pre IS NOT NULL"]
        params = []
        if team:
            where_clauses.append("(home_team = ? OR away_team = ?)"); params.extend([team, team])
        if league:
            where_clauses.append("league = ?"); params.append(league)
        if season:
            where_clauses.append("season = ?"); params.append(season)
        where_sql = " AND ".join(where_clauses)

        sql = f"""
            SELECT date, league, season, home_team, elo_home_pre as elo, 'home' as venue
            FROM matches WHERE {where_sql}
            UNION ALL
            SELECT date, league, season, away_team, elo_away_pre as elo, 'away' as venue
            FROM matches WHERE {where_sql} ORDER BY date
        """
        return self.execute(sql, tuple(params + params))

    def get_goal_timing_stats(self, league: str = None, season: str = None) -> QueryResult:
        where_clauses = ["first_goal_time IS NOT NULL"]; params = []
        if league: where_clauses.append("league = ?"); params.append(league)
        if season: where_clauses.append("season = ?"); params.append(season)
        where_sql = " AND ".join(where_clauses)

        sql = f"""
            SELECT CASE
                WHEN first_goal_time <= 15 THEN '0-15'
                WHEN first_goal_time <= 30 THEN '16-30'
                WHEN first_goal_time <= 45 THEN '31-45'
                WHEN first_goal_time <= 60 THEN '46-60'
                WHEN first_goal_time <= 75 THEN '61-75'
                ELSE '76-90' END as minute_bucket,
                COUNT(*) as goals,
                ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 1) as pct
            FROM matches WHERE {where_sql} GROUP BY minute_bucket ORDER BY minute_bucket
        """
        return self.execute(sql, tuple(params))

    def get_h2h(self, team1: str, team2: str, limit: int = 20) -> QueryResult:
        sql = """SELECT * FROM matches
            WHERE ((home_team = ? AND away_team = ?) OR (home_team = ? AND away_team = ?))
            ORDER BY date DESC LIMIT ?"""
        return self.execute(sql, (team1, team2, team2, team1, limit))


def init_database(parquet_path: str = "data/processed/matches_latest.parquet") -> DatabaseManager:
    db = DatabaseManager()
    db.create_tables_from_schema()
    if Path(parquet_path).exists():
        df = pd.read_parquet(parquet_path)
        logger.info(f"Loading {len(df)} matches into {db.engine}...")
        db.insert_matches(df)
        logger.info("Database initialization complete")
    else:
        logger.warning(f"Parquet not found: {parquet_path}. Run ingestion first.")
    return db


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Football Database CLI")
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--query", type=str)
    parser.add_argument("--league-table", nargs=2)
    parser.add_argument("--xg-analysis", nargs="*")
    parser.add_argument("--value-bets", nargs="*")
    parser.add_argument("--h2h", nargs=2)
    parser.add_argument("--team", type=str)
    parser.add_argument("--engine", choices=["duckdb", "sqlite"], default="duckdb")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    db = DatabaseManager(prefer_duckdb=(args.engine == "duckdb"))

    if args.init:
        init_database()
    elif args.query:
        result = db.execute(args.query)
        print(f"Rows: {result.row_count}, Time: {result.execution_time_ms:.1f}ms")
        print(result.data.to_string())
    elif args.league_table:
        result = db.get_league_table(args.league_table[0], args.league_table[1])
        print(result.data.to_string(index=False))
    elif args.xg_analysis:
        result = db.get_xg_analysis(args.xg_analysis[0] if args.xg_analysis else None,
                                     args.xg_analysis[1] if len(args.xg_analysis) > 1 else None)
        print(result.data.to_string(index=False))
    elif args.value_bets:
        result = db.get_value_bets(league=args.value_bets[0] if args.value_bets else None,
                                    season=args.value_bets[1] if len(args.value_bets) > 1 else None)
        print(result.data.to_string(index=False))
    elif args.h2h:
        result = db.get_h2h(args.h2h[0], args.h2h[1])
        print(result.data.to_string(index=False))
    elif args.team:
        result = db.get_team_matches(args.team)
        print(result.data.to_string(index=False))
    else:
        parser.print_help()