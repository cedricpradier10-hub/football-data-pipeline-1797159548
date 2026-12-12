#!/usr/bin/env python3
"""
Football Data Pipeline - Backtesting Module
Test betting strategies on 10+ years of historical data with football-data.co.uk
"""

import sys
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict
from abc import ABC, abstractmethod
from collections import defaultdict
import pandas as pd
import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from database import DatabaseManager

logger = logging.getLogger(__name__)


@dataclass
class Bet:
    match_id: str
    date: str
    league: str
    season: str
    home_team: str
    away_team: str
    bet_type: str
    odds: float
    stake: float
    result: Optional[str] = None
    pnl: float = 0.0


@dataclass
class BacktestResult:
    strategy_name: str
    total_bets: int
    wins: int
    losses: int
    pushes: int
    win_rate: float
    total_staked: float
    total_returned: float
    profit: float
    roi: float
    max_drawdown: float
    sharpe_ratio: float
    bets: List[Bet]
    monthly_pnl: Dict[str, float]


class Strategy(ABC):
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    def generate_bets(self, matches: pd.DataFrame) -> List[Bet]:
        pass


class ValueBetStrategy(Strategy):
    def __init__(self, min_edge: float = 0.05, stake: float = 1.0, kelly_fraction: float = 0.25):
        self.min_edge = min_edge
        self.base_stake = stake
        self.kelly_fraction = kelly_fraction

    def name(self) -> str:
        return f"ValueBet_Edge{self.min_edge:.0%}_Kelly{self.kelly_fraction:.0%}"

    def generate_bets(self, matches: pd.DataFrame) -> List[Bet]:
        bets = []
        from math import exp, factorial

        for _, row in matches.iterrows():
            if not all(pd.notna([row['odds_home'], row['odds_draw'], row['odds_away'],
                                row['xG_home'], row['xG_away']])):
                continue

            xg_h, xg_a = row['xG_home'], row['xG_away']
            probs = {'H': 0, 'D': 0, 'A': 0}
            for hg in range(7):
                for ag in range(7):
                    p = exp(-xg_h) * xg_h**hg / factorial(hg) * exp(-xg_a) * xg_a**ag / factorial(ag)
                    if hg > ag: probs['H'] += p
                    elif hg == ag: probs['D'] += p
                    else: probs['A'] += p

            implied = {
                'H': 1.0 / row['odds_home'] * 1.05,
                'D': 1.0 / row['odds_draw'] * 1.05,
                'A': 1.0 / row['odds_away'] * 1.05
            }

            for outcome in ['H', 'D', 'A']:
                edge = probs[outcome] - implied[outcome]
                if edge >= self.min_edge:
                    b = row[f'odds_{outcome.lower()}'] - 1
                    p = probs[outcome]
                    kelly = (b * p - (1 - p)) / b if b > 0 else 0
                    stake = max(0, self.base_stake * self.kelly_fraction * kelly)
                    if stake > 0.01:
                        bets.append(Bet(
                            match_id=row['match_id'], date=row['date'], league=row['league'],
                            season=row['season'], home_team=row['home_team'],
                            away_team=row['away_team'], bet_type=outcome,
                            odds=row[f'odds_{outcome.lower()}'], stake=round(stake, 2)
                        ))
        return bets


class FixedStakeValueBetStrategy(ValueBetStrategy):
    def __init__(self, min_edge: float = 0.05, stake: float = 1.0):
        super().__init__(min_edge=min_edge, stake=stake, kelly_fraction=0)
        self.fixed_stake = stake

    def name(self) -> str:
        return f"FixedStake_ValueBet_Edge{self.min_edge:.0%}"

    def generate_bets(self, matches: pd.DataFrame) -> List[Bet]:
        bets = super().generate_bets(matches)
        for bet in bets:
            bet.stake = self.fixed_stake
        return bets


class HomeFavoriteStrategy(Strategy):
    def __init__(self, max_odds: float = 1.8, stake: float = 1.0):
        self.max_odds = max_odds
        self.stake = stake

    def name(self) -> str:
        return f"HomeFav_Odds{self.max_odds}"

    def generate_bets(self, matches: pd.DataFrame) -> List[Bet]:
        bets = []
        for _, row in matches.iterrows():
            if pd.notna(row['odds_home']) and row['odds_home'] <= self.max_odds:
                if pd.notna(row['home_score']):
                    bets.append(Bet(
                        match_id=row['match_id'], date=row['date'], league=row['league'],
                        season=row['season'], home_team=row['home_team'],
                        away_team=row['away_team'], bet_type='H',
                        odds=row['odds_home'], stake=self.stake
                    ))
        return bets


class DrawStrategy(Strategy):
    def __init__(self, min_odds: float = 3.0, max_odds: float = 4.0, stake: float = 1.0):
        self.min_odds = min_odds
        self.max_odds = max_odds
        self.stake = stake

    def name(self) -> str:
        return f"Draw_Odds{self.min_odds}-{self.max_odds}"

    def generate_bets(self, matches: pd.DataFrame) -> List[Bet]:
        bets = []
        for _, row in matches.iterrows():
            if (pd.notna(row['odds_draw']) and
                self.min_odds <= row['odds_draw'] <= self.max_odds and
                pd.notna(row['home_score'])):
                bets.append(Bet(
                    match_id=row['match_id'], date=row['date'], league=row['league'],
                    season=row['season'], home_team=row['home_team'],
                    away_team=row['away_team'], bet_type='D',
                    odds=row['odds_draw'], stake=self.stake
                ))
        return bets


class BacktestEngine:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def load_historical_data(self, league: str = None, season: str = None,
                             start_date: str = None, end_date: str = None,
                             min_matches: int = 10, require_xg: bool = False) -> pd.DataFrame:
        where = ["home_score IS NOT NULL", "away_score IS NOT NULL"]
        params = []
        if league: where.append("league = ?"); params.append(league)
        if season: where.append("season = ?"); params.append(season)
        if start_date: where.append("date >= ?"); params.append(start_date)
        if end_date: where.append("date <= ?"); params.append(end_date)
        where.extend(["odds_home IS NOT NULL", "odds_draw IS NOT NULL", "odds_away IS NOT NULL"])
        if require_xg:
            where.extend(["xG_home IS NOT NULL", "xG_away IS NOT NULL"])

        sql = f"SELECT * FROM matches WHERE {' AND '.join(where)} ORDER BY date"
        df = self.db.execute(sql, tuple(params)).data

        league_counts = df['league'].value_counts()
        valid_leagues = league_counts[league_counts >= min_matches].index
        df = df[df['league'].isin(valid_leagues)]

        logger.info(f"Loaded {len(df)} matches for backtesting across {len(valid_leagues)} leagues")
        return df

    def run_backtest(self, strategy: Strategy, league: str = None, season: str = None,
                     start_date: str = None, end_date: str = None) -> BacktestResult:
        # Value bet strategies need xG, others don't
        require_xg = isinstance(strategy, (ValueBetStrategy, FixedStakeValueBetStrategy))
        df = self.load_historical_data(league, season, start_date, end_date, require_xg=require_xg)
        if len(df) == 0:
            return BacktestResult(strategy.name(), 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, [], {})

        bets = strategy.generate_bets(df)
        if not bets:
            return BacktestResult(strategy.name(), 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, [], {})

        # Deduplicate match results first (take first occurrence)
        match_results = df.drop_duplicates(subset='match_id', keep='first').set_index('match_id')
        for bet in bets:
            if bet.match_id in match_results.index:
                match = match_results.loc[bet.match_id]
                result_val = match['result']
                if bet.bet_type == 'H':
                    bet.result = 'W' if result_val == 'H' else ('P' if result_val == 'D' else 'L')
                elif bet.bet_type == 'D':
                    bet.result = 'W' if result_val == 'D' else 'L'
                elif bet.bet_type == 'A':
                    bet.result = 'W' if result_val == 'A' else ('P' if result_val == 'D' else 'L')

                if bet.result == 'W':
                    bet.pnl = bet.stake * (bet.odds - 1)
                elif bet.result == 'L':
                    bet.pnl = -bet.stake
                else:
                    bet.pnl = 0

        return self._calculate_metrics(strategy.name(), bets)

    def _calculate_metrics(self, strategy_name: str, bets: List[Bet]) -> BacktestResult:
        if not bets:
            return BacktestResult(strategy_name, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, [], {})

        total_bets = len(bets)
        wins = sum(1 for b in bets if b.result == 'W')
        losses = sum(1 for b in bets if b.result == 'L')
        pushes = sum(1 for b in bets if b.result == 'P')
        win_rate = wins / (wins + losses) if (wins + losses) > 0 else 0

        total_staked = sum(b.stake for b in bets)
        total_returned = sum(b.stake + b.pnl for b in bets)
        profit = total_returned - total_staked
        roi = profit / total_staked if total_staked > 0 else 0

        monthly_pnl = defaultdict(float)
        for bet in bets:
            month = str(bet.date)[:7] if bet.date else 'unknown'
            monthly_pnl[month] += bet.pnl

        running_pnl = 0
        peak = 0
        max_dd = 0
        for bet in bets:
            running_pnl += bet.pnl
            if running_pnl > peak:
                peak = running_pnl
            dd = peak - running_pnl
            if dd > max_dd:
                max_dd = dd

        pnls = [b.pnl for b in bets if b.result in ('W', 'L')]
        sharpe = np.mean(pnls) / np.std(pnls) * np.sqrt(252) if len(pnls) > 1 and np.std(pnls) > 0 else 0

        return BacktestResult(
            strategy_name=strategy_name, total_bets=total_bets, wins=wins,
            losses=losses, pushes=pushes, win_rate=win_rate,
            total_staked=total_staked, total_returned=total_returned,
            profit=profit, roi=roi, max_drawdown=max_dd, sharpe_ratio=sharpe,
            bets=bets, monthly_pnl=dict(monthly_pnl)
        )

    def run_multiple_strategies(self, strategies: List[Strategy],
                                league: str = None, season: str = None,
                                start_date: str = None, end_date: str = None) -> List[BacktestResult]:
        results = []
        for strategy in strategies:
            logger.info(f"Running backtest: {strategy.name()}")
            result = self.run_backtest(strategy, league, season, start_date, end_date)
            results.append(result)
        return results

    def compare_strategies(self, results: List[BacktestResult]) -> pd.DataFrame:
        data = []
        for r in results:
            data.append({
                'Strategy': r.strategy_name, 'Bets': r.total_bets,
                'Win%': f"{r.win_rate:.1%}", 'ROI': f"{r.roi:.1%}",
                'Profit': f"{r.profit:.2f}", 'Max DD': f"{r.max_drawdown:.2f}",
                'Sharpe': f"{r.sharpe_ratio:.2f}", 'Staked': f"{r.total_staked:.2f}"
            })
        return pd.DataFrame(data)


def optimize_strategy_params(db: DatabaseManager, strategy_class: type,
                             param_grid: Dict[str, List],
                             league: str = None, season: str = None) -> Dict[str, Any]:
    best_result = None
    best_params = None
    best_roi = -float('inf')

    import itertools
    keys = list(param_grid.keys())
    values = list(param_grid.values())

    for combo in itertools.product(*values):
        params = dict(zip(keys, combo))
        try:
            strategy = strategy_class(**params)
            engine = BacktestEngine(db)
            result = engine.run_backtest(strategy, league, season)

            if result.total_bets >= 50 and result.roi > best_roi:
                best_roi = result.roi
                best_result = result
                best_params = params
                logger.info(f"New best: {params} -> ROI: {result.roi:.2%}")
        except Exception as e:
            logger.warning(f"Params {params} failed: {e}")

    return {'best_params': best_params, 'best_result': best_result, 'best_roi': best_roi}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Football Backtesting")
    parser.add_argument("--league", type=str)
    parser.add_argument("--season", type=str)
    parser.add_argument("--start", type=str)
    parser.add_argument("--end", type=str)
    parser.add_argument("--strategy", type=str, default="value_bet",
                        choices=["value_bet", "fixed_value_bet", "home_fav", "draw"])
    parser.add_argument("--edge", type=float, default=0.05)
    parser.add_argument("--stake", type=float, default=1.0)
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--optimize", action="store_true")

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)

    db = DatabaseManager()
    engine = BacktestEngine(db)

    if args.compare:
        strategies = [
            ValueBetStrategy(min_edge=0.03, stake=1.0),
            ValueBetStrategy(min_edge=0.05, stake=1.0),
            ValueBetStrategy(min_edge=0.08, stake=1.0),
            FixedStakeValueBetStrategy(min_edge=0.05, stake=1.0),
            HomeFavoriteStrategy(max_odds=1.8, stake=1.0),
            HomeFavoriteStrategy(max_odds=2.0, stake=1.0),
            DrawStrategy(min_odds=3.0, max_odds=4.0, stake=1.0),
        ]
        results = engine.run_multiple_strategies(strategies, args.league, args.season, args.start, args.end)
        df = engine.compare_strategies(results)
        print(df.to_string(index=False))

    elif args.optimize:
        param_grid = {'min_edge': [0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08], 'stake': [0.5, 1.0, 2.0]}
        result = optimize_strategy_params(db, ValueBetStrategy, param_grid, args.league, args.season)
        print(f"Best params: {result['best_params']}")
        if result['best_result']:
            print(f"Best ROI: {result['best_roi']:.2%}")

    else:
        if args.strategy == "value_bet":
            strategy = ValueBetStrategy(min_edge=args.edge, stake=args.stake)
        elif args.strategy == "fixed_value_bet":
            strategy = FixedStakeValueBetStrategy(min_edge=args.edge, stake=args.stake)
        elif args.strategy == "home_fav":
            strategy = HomeFavoriteStrategy(max_odds=2.0, stake=args.stake)
        elif args.strategy == "draw":
            strategy = DrawStrategy(min_odds=3.0, max_odds=4.0, stake=args.stake)
        else:
            strategy = ValueBetStrategy(min_edge=args.edge, stake=args.stake)

        result = engine.run_backtest(strategy, args.league, args.season, args.start, args.end)

        print(f"\n{'='*50}")
        print(f"Strategy: {result.strategy_name}")
        print(f"{'='*50}")
        print(f"Total Bets:   {result.total_bets}")
        print(f"Wins:         {result.wins}")
        print(f"Losses:       {result.losses}")
        print(f"Pushes:       {result.pushes}")
        print(f"Win Rate:     {result.win_rate:.2%}")
        print(f"Total Staked: {result.total_staked:.2f}")
        print(f"Profit:       {result.profit:.2f}")
        print(f"ROI:          {result.roi:.2%}")
        print(f"Max Drawdown: {result.max_drawdown:.2f}")
        print(f"Sharpe:       {result.sharpe_ratio:.2f}")

        if result.monthly_pnl:
            print(f"\nMonthly P&L:")
            for month, pnl in sorted(result.monthly_pnl.items()):
                print(f"  {month}: {pnl:+.2f}")