"""
Predictor v2 - Orchestrateur principal utilisant UnifiedClient
Utilise tous les 20+ providers via UnifiedClient pour analyser les matchs.
"""

import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional, Tuple

# Import des clients unifiés
from .unified_client import UnifiedClient, UnifiedMatch, create_unified_client
from .xg import XGClient
from .weather import WeatherClient


class PredictorV2:
    """Nouveau prédicteur utilisant le client unifié multi-providers."""

    def __init__(
        self,
        data_dir: Optional[str] = None,
        sportmonks_key: Optional[str] = None,
        odds_api_key: Optional[str] = None,
        football_data_key: Optional[str] = None
    ):
        self.data_dir = Path(data_dir) if data_dir else Path(__file__).resolve().parent.parent.parent / 'data'

        # Client unifié avec tous les providers
        self.unified = create_unified_client(
            sportmonks_key=sportmonks_key,
            odds_api_key=odds_api_key,
            football_data_key=football_data_key
        )

        # Clients spécialisés (xG, météo)
        self.xg_client = XGClient()
        self.weather_client = WeatherClient()

        # League keys pour les 5 ligues principales
        self.league_keys = [
            "premier_league",
            "la_liga",
            "bundesliga",
            "serie_a",
            "ligue_1",
            "championship",
            "eredivisie",
            "primeira_liga",
        ]

    def _get_matches_for_analysis(self, days: int = 30) -> List[UnifiedMatch]:
        """Récupère les matchs via UnifiedClient."""
        return self.unified.get_fixtures(
            days_ahead=days,
            league_keys=self.league_keys
        )

    def _calculate_poisson_probability(self, lambda_home: float, lambda_away: float) -> Dict[str, float]:
        """Calcule les probabilités de score avec distribution de Poisson."""
        max_goals = 6
        probs = {}
        lambda_total = lambda_home + lambda_away

        import math
        for gh in range(max_goals + 1):
            for ga in range(max_goals + 1):
                prob = (lambda_home ** gh) * (lambda_away ** ga) * math.exp(-lambda_total) / math.factorial(gh) / math.factorial(ga)
                probs[f"{gh}-{ga}"] = prob

        return probs

    def _calculate_expected_goals(self, home_team: str, away_team: str, league_key: str) -> Tuple[float, float]:
        """Calcule les xG attendus."""
        xg_data = self.xg_client.get_xg(home_team, away_team, league_key)
        if not xg_data:
            return 1.5, 1.5

        xg_home = float(xg_data['xG_home']) if xg_data['xG_home'] else 1.5
        xg_away = float(xg_data['xG_away']) if xg_data['xG_away'] else 1.5
        return xg_home, xg_away

    def _get_weather_impact(self, city: str, match_date: date) -> Dict:
        """Impact météo sur le match."""
        try:
            weather = self.weather_client.get_weather(city, match_date)
            temp = weather.get('temperature_c') or 15.0
            return {
                'temperature_c': temp,
                'humidity_percent': weather.get('humidity_percent') or 60,
                'condition': weather.get('condition') or 'cloudy',
                'wind_speed_kmh': weather.get('wind_speed_kmh') or 10.0,
                'source': weather.get('source') or 'default'
            }
        except Exception:
            return {
                'temperature_c': 15.0,
                'humidity_percent': 60,
                'condition': 'cloudy',
                'wind_speed_kmh': 10.0,
                'source': 'default'
            }

    def _calculate_lambdas(self, xg_home: float, xg_away: float,
                           home_pos: int, away_pos: int,
                           weather: Dict, competition_type: str,
                           h2h_matches: List[Dict]) -> Tuple[float, float]:
        """Calcule les lambdas Poisson avec facteurs contextuels (calibrés)."""
        # Paramètres calibrés via grid search sur données historiques
        home_adv = 1.10
        pos_weight = 0.01
        form_weight = 0.15
        weather_weight = 0.02
        cup_weight = 0.05

        pos_factor = 1.0
        if home_pos and away_pos:
            pos_diff = away_pos - home_pos
            pos_factor = 1.0 + (pos_diff * pos_weight)

        form_factor = 1.0
        if h2h_matches:
            home_h2h_wins = sum(1 for m in h2h_matches
                                if m.get('home_team') == 'home' and
                                m.get('home_score') and m.get('away_score') and
                                m['home_score'] > m['away_score'])
            h2h_total = len(h2h_matches)
            if h2h_total > 0:
                form_factor = 1.0 + ((home_h2h_wins / h2h_total - 0.5) * form_weight)

        weather_factor = 1.0
        temp = weather.get('temperature_c', 15)
        if temp is not None:
            if temp > 25:
                weather_factor = 1.0 - weather_weight
            elif temp < 5:
                weather_factor = 1.0 + weather_weight

        cup_factor = 1.0
        cup_keywords = ['cup', 'coupe', 'pokal', 'coppa', 'copa', 'beker', 'taca']
        if any(kw in competition_type.lower() for kw in cup_keywords):
            cup_factor = 1.0 + cup_weight

        lambda_home = max(0.5, xg_home * home_adv * pos_factor * form_factor * weather_factor * cup_factor)
        lambda_away = max(0.5, xg_away * pos_factor * form_factor * weather_factor * cup_factor)

        return lambda_home, lambda_away

    def _calculate_odds_from_lambdas(self, lambda_home: float, lambda_away: float) -> Dict[str, float]:
        """Calcule les cotes 1X2, over/under à partir des lambdas Poisson."""
        import math

        p_home = lambda_home / (lambda_home + lambda_away)
        p_away = lambda_away / (lambda_home + lambda_away)
        p_draw = max(0.15, 0.30 - abs(lambda_home - lambda_away) * 0.3)

        total = p_home + p_draw + p_away
        p_home /= total
        p_draw /= total
        p_away /= total

        margin = 1.05

        total_goals = lambda_home + lambda_away
        p_over = 1.0 - sum(math.exp(-total_goals) * (total_goals ** k) / math.factorial(k) for k in range(3))
        p_under = 1.0 - p_over
        p_over = max(0.25, min(0.75, p_over))
        p_under = max(0.25, min(0.75, p_under))

        return {
            '1': round(margin / p_home, 2),
            'X': round(margin / p_draw, 2),
            '2': round(margin / p_away, 2),
            'over_2.5': round(margin / p_over, 2),
            'under_2.5': round(margin / p_under, 2),
        }

    def _detect_value_bets(self, mes_cotes: Dict, bookmaker_odds: Dict,
                           lambda_home: float, lambda_away: float,
                           home_team: str, away_team: str,
                           competition_type: str) -> List[Dict]:
        """Détecte les value bets (>5% écart vs bookmakers)."""
        value_bets = []

        if not bookmaker_odds:
            return []

        cote_map = {
            '1': ('home', 'home'),
            'X': ('draw', 'draw'),
            '2': ('away', 'away'),
            'over_2.5': ('over_2.5', 'over_2.5'),
            'under_2.5': ('under_2.5', 'under_2.5'),
        }

        for our_key, (our_odd_key, book_key) in cote_map.items():
            our_odd = mes_cotes.get(our_key)
            book_odd = bookmaker_odds.get(book_key)

            if our_odd and book_odd:
                try:
                    book_odd_f = float(book_odd)
                    if book_odd_f > 0:
                        gap_pct = (our_odd / book_odd_f - 1) * 100
                        if gap_pct > 5.0:
                            value_bets.append({
                                'type': our_key,
                                'home_team': home_team,
                                'away_team': away_team,
                                'ma_cote': our_odd,
                                'cote_bookmaker': round(book_odd_f, 2),
                                'ecart_pct': round(gap_pct, 1),
                                'confiance': 'ELEVEE' if gap_pct > 10 else 'MOYENNE',
                                'raison': f'Ecart {gap_pct:.1f}% vs bookmaker'
                            })
                except (ValueError, TypeError):
                    continue

        return value_bets

    def _get_team_position(self, team_name: str, league_key: str) -> int:
        """Retourne la position d'une équipe via standings unifiés."""
        standings = self.unified.get_standings(league_key)
        for standing in standings:
            if team_name.lower().replace(' ', '').replace('-', '') == standing.team_name.lower().replace(' ', '').replace('-', ''):
                return standing.position
        return 10

    def _analyze_match(self, match: UnifiedMatch) -> Dict:
        """Analyse un match et retourne les prédictions."""
        home_team = match.home_team
        away_team = match.away_team
        date_str = match.date
        league_key = match.league_key if hasattr(match, 'league_key') else self._guess_league_key(match)
        competition_type = match.competition_type

        match_date = self._parse_date(date_str)
        city = home_team

        # 1. Météo
        weather = self._get_weather_impact(city, match_date)

        # 2. Cotes bookmakers (via UnifiedClient)
        odds = self.unified.get_best_odds(home_team, away_team)
        bookmaker_odds = odds.get('best_odds', {}) if odds else {}

        # 3. xG
        xg_home, xg_away = self._calculate_expected_goals(home_team, away_team, league_key)

        # 4. H2H
        h2h_matches = self.unified.get_h2h(home_team, away_team, league_key)

        # 5. Classements
        home_pos = self._get_team_position(home_team, league_key)
        away_pos = self._get_team_position(away_team, league_key)

        # 6. Calcul lambdas
        lambda_home, lambda_away = self._calculate_lambdas(xg_home, xg_away, home_pos, away_pos,
                                                            weather, competition_type, h2h_matches)

        # 7. Probabilités scores
        score_probs = self._calculate_poisson_probability(lambda_home, lambda_away)

        # 8. Cotes maison
        mes_cotes = self._calculate_odds_from_lambdas(lambda_home, lambda_away)

        # 9. Value bets
        value_bets = self._detect_value_bets(mes_cotes, bookmaker_odds, lambda_home, lambda_away,
                                              home_team, away_team, competition_type)

        # 10. Déterminer pronostic 1X2
        prob_1 = 1 / mes_cotes.get('1', 2.0)
        prob_X = 1 / mes_cotes.get('X', 3.5)
        prob_2 = 1 / mes_cotes.get('2', 3.0)

        if prob_1 > prob_X and prob_1 > prob_2:
            pronostic_1x2 = '1'
        elif prob_X > prob_1 and prob_X > prob_2:
            pronostic_1x2 = 'X'
        else:
            pronostic_1x2 = '2'

        # Generate match_id
        league_abbrev = {
            'Premier League': 'PL', 'Championship': 'CHAMP', 'League One': 'L1', 'League Two': 'L2',
            'Ligue 1': 'FL1', 'Ligue 2': 'FL2', 'Bundesliga': 'BL1', '2. Bundesliga': 'BL2',
            'Serie A': 'SA', 'Serie B': 'SA2', 'La Liga': 'PD', 'Segunda Division': 'PD2',
            'Eredivisie': 'ED', 'Primeira Liga': 'POR1', 'Süper Lig': 'SL',
            'Scottish Premiership': 'SCP', 'MLS': 'MLS', 'Brasileirao': 'BRA1',
        }
        league_name = match.league if hasattr(match, 'league') else competition_type
        comp_abbrev = league_abbrev.get(league_name, 'XX')
        journee = match.journee if hasattr(match, 'journee') else 'J?'
        if journee and not journee.startswith('J'):
            journee = f'J{journee}'

        home_short = home_team.replace(' ', '').replace('.', '').replace("'", '')[:3].upper()
        away_short = away_team.replace(' ', '').replace('.', '').replace("'", '')[:3].upper()
        date_key = date_str.replace('-', '')
        match_id = f"{comp_abbrev}_{journee}_{home_short}_{away_short}_{date_key}"

        # Construire la date/heure UTC pour le match
        match_datetime_utc = self._format_match_datetime_utc(date_str, match.time)

        return {
            'id': match_id,
            'date': date_str,
            'date_heure_utc': match_datetime_utc,
            'competition': competition_type,
            'journee': journee,
            'heure': match.time or 'TBD',
            'domicile': home_team,
            'exterieur': away_team,
            'cotes_bookmaker': bookmaker_odds,
            'mes_cotes': mes_cotes,
            'pronostics': {
                '1X2': pronostic_1x2,
                'double_chance': '1X' if pronostic_1x2 != '2' else 'X2',
                'over_under_2.5': 'Over' if mes_cotes.get('over_2.5', 2.0) < mes_cotes.get('under_2.5', 2.0) else 'Under',
                'btts': 'Oui',
                'score_exact': sorted(score_probs, key=score_probs.get, reverse=True)[:3],
                'buteurs': [],
                'combiné_value': 'Value calculée',
                'combiné_safe': 'Safe calculé',
            },
            'statut': 'EN_ATTENTE',
            'analyse': f'{home_team} vs {away_team} en {competition_type} le {date_str}. xG domicile: {xg_home:.2f}, xG extérieur: {xg_away:.2f}.',
            'value_bets': value_bets,
            'providers_used': list(self.unified.providers.keys()),
            # Data for XG model calibration
            'xg_home': round(xg_home, 2),
            'xg_away': round(xg_away, 2),
            'home_position': home_pos,
            'away_position': away_pos,
            'lambda_home': round(lambda_home, 3),
            'lambda_away': round(lambda_away, 3),
            'temperature_c': weather.get('temperature_c'),
            'competition_type': competition_type,
            'h2h_matches': h2h_matches[:5] if h2h_matches else [],  # Store first 5 for calibration
        }

    def _guess_league_key(self, match: UnifiedMatch) -> str:
        """Devine la league key depuis le match."""
        league_lower = match.league.lower() if match.league else ''
        if 'premier' in league_lower or 'epl' in league_lower:
            return 'premier_league'
        elif 'liga' in league_lower or 'laliga' in league_lower:
            return 'la_liga'
        elif 'bundesliga' in league_lower:
            return 'bundesliga'
        elif 'serie' in league_lower or 'italy' in league_lower:
            return 'serie_a'
        elif 'ligue 1' in league_lower or 'france' in league_lower:
            return 'ligue_1'
        elif 'championship' in league_lower:
            return 'championship'
        return 'premier_league'  # default

    def _parse_date(self, date_str: str) -> date:
        try:
            return datetime.strptime(date_str, '%Y-%m-%d').date()
        except:
            return date.today()

    def _format_match_datetime_utc(self, date_str: str, time_str: str) -> str:
        """
        Formate la date et l'heure du match en format UTC.
        Format de sortie: 'YYYY-MM-DD HH:MM UTC'
        """
        try:
            # Parser la date
            match_date = datetime.strptime(date_str, '%Y-%m-%d').date()

            # Parser l'heure si disponible
            if time_str and time_str != 'TBD':
                # Nettoyer l'heure (peut être au format HH:MM ou H:MM)
                time_parts = time_str.split(':')
                if len(time_parts) == 2:
                    hour = int(time_parts[0])
                    minute = int(time_parts[1])
                    match_time = time(hour, minute)
                else:
                    match_time = time(0, 0)
            else:
                match_time = time(0, 0)

            # Combiner date et heure
            match_datetime = datetime.combine(match_date, match_time)

            # Formater en UTC
            return match_datetime.strftime('%Y-%m-%d %H:%M UTC')
        except Exception:
            # Fallback si erreur de parsing
            return f'{date_str} 00:00 UTC'

    def predict_all(self, days: int = 30) -> List[Dict]:
        """Analyse tous les matchs."""
        matches = self._get_matches_for_analysis(days)
        predictions = []

        for match in matches:
            prediction = self._analyze_match(match)
            if prediction:
                predictions.append(prediction)

        return predictions

    def run(self, days: int = 30) -> List[Dict]:
        """Exécute la prédiction complète."""
        print(f"Analyse des matchs pour les prochains {days} jours...")
        predictions = self.predict_all(days)

        self._save_predictions_to_history(predictions)

        return predictions

    def _save_predictions_to_history(self, predictions: List[Dict]):
        """Sauvegarde dans historique_matchs.json."""
        import json
        from datetime import datetime

        history_file = Path("C:/Users/cedri/agent-football/historique_matchs.json")
        history = []
        if history_file.exists():
            try:
                with open(history_file, 'r', encoding='utf-8-sig') as f:
                    history = json.load(f)
            except Exception:
                history = []

        for pred in predictions:
            match_key = pred.get('id', '')
            existing = next((h for h in history if h.get('id') == match_key), None)

            if existing:
                pred['statut'] = 'ANALYZED'
                pred['predicted_at'] = datetime.now().isoformat()
                pred['prediction_version'] = 'v2.0'
            else:
                pred['statut'] = 'EN_ATTENTE'
                pred['predicted_at'] = datetime.now().isoformat()
                pred['prediction_version'] = 'v2.0'

            history.append(pred)

        with open(history_file, 'w', encoding='utf-8') as f:
            json.dump(history, f, indent=2, ensure_ascii=False)

        print(f"Sauvegarde des prédictions dans {history_file}")

    def close(self):
        """Ferme les connexions."""
        self.unified.close()


if __name__ == "__main__":
    import os
    # Test avec clés d'environnement
    sportmonks_key = os.getenv('SPORTMONKS_API_KEY')
    odds_api_key = os.getenv('ODDS_API_KEY')
    football_data_key = os.getenv('FOOTBALL_DATA_API_KEY')

    predictor = PredictorV2(
        sportmonks_key=sportmonks_key,
        odds_api_key=odds_api_key,
        football_data_key=football_data_key
    )

    predictions = predictor.run(days=7)
    print(f"Total: {len(predictions)} prédictions")

    predictor.close()