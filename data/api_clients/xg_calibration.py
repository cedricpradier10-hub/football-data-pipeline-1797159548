"""
XG Model Calibration Module
Validates and optimizes the Poisson lambda coefficients against historical data.
"""

import csv
import json
import logging
import math
import statistics
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from datetime import datetime
from dataclasses import dataclass

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class CalibrationResult:
    """Result of model calibration."""
    home_adv: float
    pos_weight: float
    form_weight: float
    weather_weight: float
    cup_weight: float
    log_likelihood: float
    brier_score: float
    rmse_goals: float
    timestamp: str = datetime.now().isoformat()


class XGModelCalibrator:
    """Calibrates XG/Poisson model parameters against historical match data."""

    def __init__(self, history_file: Optional[str] = None):
        self.history_file = Path(history_file) if history_file else Path("historique_matchs.json")
        self.matches: List[Dict] = []

    def load_history(self) -> int:
        """Load historical matches for calibration."""
        if not self.history_file.exists():
            logger.warning(f"History file not found: {self.history_file}")
            return 0

        try:
            with open(self.history_file, 'r', encoding='utf-8-sig') as f:
                self.matches = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load history: {e}")
            return 0

        # Filter for finished matches with actual scores
        finished = [m for m in self.matches if m.get('statut') == 'FINISHED' and m.get('home_score') is not None]
        logger.info(f"Loaded {len(self.matches)} total matches, {len(finished)} finished with scores")
        return len(finished)

    def calculate_model_predictions(
        self,
        match: Dict,
        home_adv: float = 1.15,
        pos_weight: float = 0.02,
        form_weight: float = 0.3,
        weather_weight: float = 0.05,
        cup_weight: float = 0.1
    ) -> Tuple[float, float]:
        """Calculate expected lambdas for a match using current model."""
        xg_home = float(match.get('xg_home', 1.5))
        xg_away = float(match.get('xg_away', 1.5))

        # Home advantage
        lambda_home = xg_home * home_adv
        lambda_away = xg_away

        # Position factor
        home_pos = match.get('home_position', 10)
        away_pos = match.get('away_position', 10)
        if home_pos and away_pos:
            pos_diff = away_pos - home_pos
            lambda_home *= (1.0 + pos_diff * pos_weight)
            lambda_away *= (1.0 + pos_diff * pos_weight)

        # Form factor from H2H
        h2h = match.get('h2h_matches', [])
        if h2h:
            home_wins = sum(1 for m in h2h
                            if m.get('home_score') and m.get('away_score')
                            and m.get('home_score', 0) > m.get('away_score', 0))
            form = (home_wins / len(h2h) - 0.5) * form_weight
            lambda_home *= (1.0 + form)
            lambda_away *= (1.0 + form)

        # Weather factor
        temp = match.get('temperature_c', 15)
        if temp > 25:
            w_factor = 1.0 - weather_weight
        elif temp < 5:
            w_factor = 1.0 + weather_weight
        else:
            w_factor = 1.0
        lambda_home *= w_factor
        lambda_away *= w_factor

        # Cup factor
        comp = match.get('competition_type', '').lower()
        cup_kw = ['cup', 'coupe', 'pokal', 'coppa', 'copa', 'beker', 'taca']
        if any(kw in comp for kw in cup_kw):
            lambda_home *= (1.0 + cup_weight)
            lambda_away *= (1.0 + cup_weight)

        # Clamp minimum
        lambda_home = max(0.3, lambda_home)
        lambda_away = max(0.3, lambda_away)

        return lambda_home, lambda_away

    def poisson_likelihood(self, lambda_home: float, lambda_away: float,
                           home_score: int, away_score: int) -> float:
        """Calculate Poisson log-likelihood for a match result."""
        # P(X=x) = (λ^x * e^-λ) / x!
        log_prob = (home_score * math.log(lambda_home) - lambda_home - math.lgamma(home_score + 1) +
                    away_score * math.log(lambda_away) - lambda_away - math.lgamma(away_score + 1))
        return log_prob

    def poisson_probabilities(self, lambda_home: float, lambda_away: float,
                              max_goals: int = 6) -> Dict[Tuple[int, int], float]:
        """Calculate Poisson probability matrix for a match."""
        probs = {}
        for h in range(max_goals + 1):
            for a in range(max_goals + 1):
                prob = (math.exp(-lambda_home) * (lambda_home ** h) / math.factorial(h) *
                        math.exp(-lambda_away) * (lambda_away ** a) / math.factorial(a))
                probs[(h, a)] = prob
        return probs

    def evaluate_parameters(self, params: Dict[str, float]) -> Dict[str, float]:
        """Evaluate a set of parameters on historical data."""
        if not self.matches:
            return {"log_likelihood": -float('inf'), "brier": 1.0, "rmse": 10.0}

        finished = [m for m in self.matches
                    if m.get('statut') == 'FINISHED'
                    and m.get('home_score') is not None
                    and m.get('away_score') is not None
                    and m.get('xg_home') is not None
                    and m.get('xg_away') is not None]

        if not finished:
            return {"log_likelihood": -float('inf'), "brier": 1.0, "rmse": 10.0}

        log_likelihoods = []
        brier_scores = []
        goal_errors = []

        for match in finished:
            lambda_h, lambda_a = self.calculate_model_predictions(match, **params)

            # Log-likelihood
            ll = self.poisson_likelihood(lambda_h, lambda_a,
                                         match['home_score'], match['away_score'])
            log_likelihoods.append(ll)

            # Brier score for 1X2
            probs = self.poisson_probabilities(lambda_h, lambda_a)
            p_home = sum(p for (h, a), p in probs.items() if h > a)
            p_draw = sum(p for (h, a), p in probs.items() if h == a)
            p_away = sum(p for (h, a), p in probs.items() if h < a)

            actual = [1, 0, 0] if match['home_score'] > match['away_score'] else \
                     [0, 1, 0] if match['home_score'] == match['away_score'] else [0, 0, 1]
            pred = [p_home, p_draw, p_away]
            brier = sum((a - p) ** 2 for a, p in zip(actual, pred)) / 3
            brier_scores.append(brier)

            # RMSE for total goals
            pred_goals = lambda_h + lambda_a
            actual_goals = match['home_score'] + match['away_score']
            goal_errors.append((pred_goals - actual_goals) ** 2)

        return {
            "log_likelihood": sum(log_likelihoods),
            "brier": sum(brier_scores) / len(brier_scores),
            "rmse": math.sqrt(sum(goal_errors) / len(goal_errors)),
            "n_matches": len(finished)
        }

    def grid_search(self, param_grid: Dict[str, List[float]]) -> Tuple[Dict[str, float], Dict]:
        """Perform grid search over parameter space."""
        best_params = None
        best_score = float('inf')

        # Generate all combinations
        keys = list(param_grid.keys())
        values = list(param_grid.values())

        from itertools import product
        for combo in product(*values):
            params = dict(zip(keys, combo))
            result = self.evaluate_parameters(params)

            # Score = Brier + RMSE (lower is better)
            score = result["brier"] + result["rmse"] * 0.1

            if score < best_score:
                best_score = score
                best_params = params
                logger.info(f"New best: {params} -> LL={result['log_likelihood']:.2f}, "
                           f"Brier={result['brier']:.4f}, RMSE={result['rmse']:.4f}")

        return best_params, self.evaluate_parameters(best_params) if best_params else ({}, {})

    def calibrate(self, output_file: Optional[str] = None) -> CalibrationResult:
        """Run full calibration process."""
        logger.info("Starting XG model calibration...")

        # Load history
        n = self.load_history()
        if n < 50:
            logger.warning(f"Only {n} finished matches - calibration may be unreliable")

        # Define parameter grid
        param_grid = {
            "home_adv": [1.10, 1.12, 1.15, 1.18, 1.20, 1.25],
            "pos_weight": [0.01, 0.015, 0.02, 0.025, 0.03],
            "form_weight": [0.15, 0.2, 0.25, 0.3, 0.35, 0.4],
            "weather_weight": [0.02, 0.03, 0.04, 0.05, 0.06],
            "cup_weight": [0.05, 0.08, 0.1, 0.12, 0.15],
        }

        # Run grid search
        logger.info(f"Searching {np.prod([len(v) for v in param_grid.values()])} combinations...")
        best_params, best_result = self.grid_search(param_grid)

        result = CalibrationResult(
            home_adv=best_params.get("home_adv", 1.15),
            pos_weight=best_params.get("pos_weight", 0.02),
            form_weight=best_params.get("form_weight", 0.3),
            weather_weight=best_params.get("weather_weight", 0.05),
            cup_weight=best_params.get("cup_weight", 0.1),
            log_likelihood=best_result.get("log_likelihood", 0),
            brier_score=best_result.get("brier", 1.0),
            rmse_goals=best_result.get("rmse", 0),
        )

        # Save calibration
        if output_file:
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(result.__dict__, f, indent=2, ensure_ascii=False)
            logger.info(f"Calibration saved to {output_file}")

        logger.info(f"Calibration complete: {result}")
        return result


def apply_calibration_to_predictor(calibration: CalibrationResult):
    """Apply calibrated parameters to predictor_v2."""
    # This would modify the predictor_v2.py file or be imported as config
    config = {
        "home_adv": calibration.home_adv,
        "pos_weight": calibration.pos_weight,
        "form_weight": calibration.form_weight,
        "weather_weight": calibration.weather_weight,
        "cup_weight": calibration.cup_weight,
    }

    output_path = Path(__file__).parent / "xg_calibration_config.json"
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

    logger.info(f"Applied calibration config to {output_path}")
    return config


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="XG Model Calibration")
    parser.add_argument("--history", default="historique_matchs.json", help="History file path")
    parser.add_argument("--output", default="xg_calibration_result.json", help="Output file")
    parser.add_argument("--grid", action="store_true", help="Run full grid search")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)

    calibrator = XGModelCalibrator(args.history)
    result = calibrator.calibrate(args.output)

    print(f"\n=== CALIBRATION RESULT ===")
    print(f"Home Advantage: {result.home_adv:.3f}")
    print(f"Position Weight: {result.pos_weight:.4f}")
    print(f"Form Weight: {result.form_weight:.3f}")
    print(f"Weather Weight: {result.weather_weight:.4f}")
    print(f"Cup Weight: {result.cup_weight:.3f}")
    print(f"Log-Likelihood: {result.log_likelihood:.2f}")
    print(f"Brier Score: {result.brier_score:.4f}")
    print(f"RMSE Goals: {result.rmse_goals:.4f}")
    print(f"Based on {result.timestamp}")

    apply_calibration_to_predictor(result)