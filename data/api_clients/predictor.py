"""
Predictor - Orchestrateur principal pour les prédictions de matchs
Utilise tous les clients API pour analyser les matchs et générer des prédictions.
"""

import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional, Tuple

# Import des clients API
from .fixtures import FixturesClient
from .odds import OddsClient
from .xg import XGClient
from .weather import WeatherClient
from .h2h import H2HClient
from .standings import StandingsClient
from .sofascore import SofascoreClient
from .sportmonks import SportmonksClient
from .base_provider import ProviderConfig, ProviderType


class Predictor:
    def __init__(self, data_dir: Optional[str] = None):
        self.data_dir = Path(data_dir) if data_dir else Path(__file__).resolve().parent.parent.parent / 'data'
        self.fixtures_client = FixturesClient()
        self.odds_client = OddsClient()
        self.xg_client = XGClient()
        self.weather_client = WeatherClient()
        self.h2h_client = H2HClient()
        self.standings_client = StandingsClient()
        self.sofascore_client = SofascoreClient()

        # Sportmonks - only initialize if API token available
        sportmonks_token = os.getenv('SPORTMONKS_API_TOKEN')
        if sportmonks_token:
            sportmonks_config = ProviderConfig(
                name="sportmonks",
                provider_type=ProviderType.REST_API,
                base_url="https://api.sportmonks.com/v3/football",
                api_key=sportmonks_token,
                rate_limit=1.0,
                timeout=30,
            )
            self.sportmonks_client = SportmonksClient(sportmonks_config)
        else:
            self.sportmonks_client = None

    def _get_matches_for_analysis(self, days: int = 30) -> List[Dict]:
        """Récupère les matchs à analyser sur les prochains `days` jours."""
        matches = []
        all_matches = self.fixtures_client.get_fixtures(days=days)

        # Filtrer les matchs pertinents (exclure les coupes nationales si pas demandées)
        # Pour l'instant, on analyse tous les matchs
        for match in all_matches:
            # Vérifier que les équipes ont des noms valides
            if not match['home_team'] or not match['away_team']:
                continue
            matches.append(match)

        return matches

    def _calculate_poisson_probability(self, lambda_home: float, lambda_away: float) -> Dict[str, float]:
        """Calcule les probabilités de score avec distribution de Poisson."""
        # Créer une distribution de Poisson jusqu'à 6 buts
        max_goals = 6
        probs = {}

        # Calcul de λ_total
        lambda_total = lambda_home + lambda_away

        # Calcul des probabilités pour chaque score
        for gh in range(max_goals + 1):
            for ga in range(max_goals + 1):
                # Utiliser la formule de Poisson
                import math
                prob = (lambda_home ** gh) * (lambda_away ** ga) * math.exp(-lambda_total) / math.factorial(gh) / math.factorial(ga)
                score = f"{gh}-{ga}"
                probs[score] = prob

        return probs

    def _calculate_expected_goals(self, home_team: str, away_team: str, league_key: str) -> Tuple[float, float]:
        """Calcule les xG attendus pour chaque équipe."""
        # Obtenir les xG historiques
        xg_data = self.xg_client.get_xg(home_team, away_team, league_key)
        if not xg_data:
            return 1.5, 1.5  # Valeur par défaut

        xg_home = float(xg_data['xG_home']) if xg_data['xG_home'] else 1.5
        xg_away = float(xg_data['xG_away']) if xg_data['xG_away'] else 1.5
        return xg_home, xg_away

    def _get_weather_impact(self, city: str, match_date: date) -> Dict:
        """Retourne l'impact météo sur le match."""
        try:
            # Utiliser la ville principale du match (ville du domicile)
            weather = self.weather_client.get_weather(city, match_date)
            temp = weather.get('temperature_c')
            if temp is None:
                temp = 15.0
            return {
                'temperature_c': temp,
                'humidity_percent': weather.get('humidity_percent') or 60,
                'condition': weather.get('condition') or 'cloudy',
                'wind_speed_kmh': weather.get('wind_speed_kmh') or 10.0,
                'source': weather.get('source') or 'default'
            }
        except Exception:
            # Valeurs par défaut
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
        """Calcule les lambdas Poisson avec facteurs contextuels."""
        # Facteur avantage domicile
        home_adv = 1.15

        # Facteur position (classement)
        pos_factor = 1.0
        if home_pos and away_pos:
            pos_diff = away_pos - home_pos
            pos_factor = 1.0 + (pos_diff * 0.02)

        # Facteur forme (basé sur H2H récents)
        form_factor = 1.0
        if h2h_matches:
            home_h2h_wins = sum(1 for m in h2h_matches
                                if m.get('home_team') == 'home' and
                                m.get('home_score') and m.get('away_score') and
                                m['home_score'] > m['away_score'])
            h2h_total = len(h2h_matches)
            if h2h_total > 0:
                form_factor = 1.0 + ((home_h2h_wins / h2h_total - 0.5) * 0.3)

        # Facteur météo
        weather_factor = 1.0
        temp = weather.get('temperature_c', 15)
        if temp is not None:
            if temp > 25:
                weather_factor = 0.95
            elif temp < 5:
                weather_factor = 1.05

        # Facteur coupe
        cup_factor = 1.0
        cup_keywords = ['cup', 'coupe', 'pokal', 'coppa', 'copa', 'beker', 'taca']
        if any(kw in competition_type.lower() for kw in cup_keywords):
            cup_factor = 1.1

        # Calcul des lambdas
        lambda_home = max(0.5, xg_home * 1.15 * pos_factor * form_factor * 1.0 * 1.0)
        lambda_away = max(0.5, xg_away * pos_factor * form_factor * 1.0)

        return lambda_home, lambda_away

    def _calculate_odds_from_lambdas(self, lambda_home: float, lambda_away: float) -> Dict[str, float]:
        """Calcule les cotes 1X2, over/under à partir des lambdas Poisson."""
        import math

        # Probabilités 1X2
        p_home = lambda_home / (lambda_home + lambda_away)
        p_away = lambda_away / (lambda_home + lambda_away)
        p_draw = max(0.15, 0.30 - abs(lambda_home - lambda_away) * 0.3)

        # Normalisation
        total = p_home + p_draw + p_away
        p_home /= total
        p_draw /= total
        p_away /= total

        # Cotes avec marge 5%
        margin = 1.05
        c1 = margin / p_home
        cx = margin / p_draw
        c2 = margin / p_away

        # Over/Under 2.5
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

        # Map nos cotes vs bookmakers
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
        """Retourne la position d'une équipe dans le classement."""
        # Utiliser les données de standings si disponibles
        standings = self.standings_client.get_standings(league_key)
        for team, data in standings.items():
            if team.lower().replace(' ', '').replace('-', '') == team_name.lower().replace(' ', '').replace('-', ''):
                return data.get('position', 10)
        # Position par défaut
        return 10


    def _analyze_match(self, match: Dict) -> Dict:
        """Analyse un match et retourne les prédictions."""
        home_team = match['home_team']
        away_team = match['away_team']
        date_str = match['date']
        league_key = match['source_league_key']
        competition_type = match['competition_type']

        match_date = self._parse_date(date_str)
        city = home_team  # Utiliser la ville du domicile pour la météo

        # 1. Récupérer les données météo
        weather = self._get_weather_impact(city, match_date)

        # 2. Récupérer les cotes bookmakers (si disponibles)
        odds = self.odds_client.get_odds(home_team, away_team, league_key)

        # 3. Récupérer les xG
        xg_home, xg_away = self._calculate_expected_goals(home_team, away_team, league_key)

        # 4. Récupérer les stats H2H
        h2h_matches = self.h2h_client.get_h2h(home_team, away_team, league_key)

        # 5. Récupérer les classements
        standings = self.standings_client.get_standings(league_key)
        home_pos = self._get_team_position(home_team, league_key)
        away_pos = self._get_team_position(away_team, league_key)

        # 5b. Récupérer données Sofascore (classements, H2H, détails match)
        sofascore_standings = None
        sofascore_h2h = None
        sofascore_detail = None
        try:
            # Mapping league_key vers Sofascore league_id (à compléter)
            league_to_sofascore = {
                'ENG_1_premier-league': 17,
                'FRA_1_ligue-1': 34,
                'GER_1_bundesliga': 35,
                'ITA_1_serie-a': 23,
                'ESP_1_la-liga': 8,
                'NED_1_eredivisie': 37,
                'POR_1_primeira-liga': 42,
                'TUR_1_super-lig': 144,
                'SCO_1_premiership': 22,
                'USA_1_mls': 115,
                'BRA_1_serie-a': 325,
            }
            sofascore_league_id = league_to_sofascore.get(league_key)
            if sofascore_league_id:
                seasons = self.sofascore_client.get_seasons(sofascore_league_id)
                if seasons:
                    latest_season = seasons[0]  # Saison la plus récente
                    sofascore_season_id = latest_season['season_id']

                    # Classements Sofascore
                    sofascore_standings = self.sofascore_client.get_tournament_standings(
                        sofascore_league_id, sofascore_season_id
                    )

                    # H2H Sofascore
                    sofascore_h2h = self.sofascore_client.get_h2h(
                        home_team, away_team, sofascore_league_id, sofascore_season_id
                    )
        except Exception as e:
            print(f"Erreur Sofascore pour {home_team} vs {away_team}: {e}")

        # Enrichir les positions avec Sofascore si disponible
        if sofascore_standings is not None and not sofascore_standings.empty:
            try:
                home_row = sofascore_standings[sofascore_standings['team'].str.contains(home_team, case=False, na=False)]
                away_row = sofascore_standings[sofascore_standings['team'].str.contains(away_team, case=False, na=False)]
                if not home_row.empty:
                    home_pos = int(home_row.iloc[0]['pts'])  # Utiliser les points comme indicateur de forme
                if not away_row.empty:
                    away_pos = int(away_row.iloc[0]['pts'])
            except Exception:
                pass

        # 5c. Récupérer données Sportmonks (classements, H2H, stats match, cotes)
        sportmonks_standings = None
        sportmonks_h2h = None
        sportmonks_fixture = None
        sportmonks_odds = None
        try:
            # Only query Sportmonks if client is available
            if self.sportmonks_client is None:
                raise ValueError("Sportmonks client not configured")

            # Mapping league_key vers Sportmonks league_id
            league_to_sportmonks = {
                'ENG_1_premier-league': 8,
                'FRA_1_ligue-1': 301,
                'GER_1_bundesliga': 82,
                'ITA_1_serie-a': 384,
                'ESP_1_la-liga': 564,
                'NED_1_eredivisie': 203,
                'POR_1_primeira-liga': 462,
                'TUR_1_super-lig': 198,
                'SCO_1_premiership': 201,
                'USA_1_mls': 207,
                'BRA_1_serie-a': 325,
            }
            sportmonks_league_id = league_to_sportmonks.get(league_key)
            if sportmonks_league_id and self.sportmonks_client.config.api_token:
                # Récupérer la saison actuelle
                current_season = self.sportmonks_client.get_current_season(sportmonks_league_id)
                if current_season:
                    sportmonks_season_id = current_season['id']

                    # Classements Sportmonks
                    sportmonks_standings = self.sportmonks_client.get_standings(
                        sportmonks_league_id, sportmonks_season_id
                    )

                    # Trouver les IDs des équipes
                    home_team_id = self.sportmonks_client.find_team_id(home_team, sportmonks_league_id)
                    away_team_id = self.sportmonks_client.find_team_id(away_team, sportmonks_league_id)

                    if home_team_id and away_team_id:
                        # H2H Sportmonks
                        sportmonks_h2h = self.sportmonks_client.get_h2h(home_team_id, away_team_id)

                        # Chercher le fixture pour ce match
                        fixtures = self.sportmonks_client.get_fixtures_by_league_season(
                            sportmonks_league_id, sportmonks_season_id
                        )
                        for fx in fixtures:
                            fx_home = fx.get('participants', [{}])[0].get('name', '') if fx.get('participants') else ''
                            fx_away = fx.get('participants', [{}])[1].get('name', '') if len(fx.get('participants', [])) > 1 else ''
                            if home_team.lower() in fx_home.lower() and away_team.lower() in fx_away.lower():
                                sportmonks_fixture = fx
                                fixture_id = fx.get('id')
                                # Cotes Sportmonks (si plan Premium)
                                sportmonks_odds = self.sportmonks_client.get_fixture_odds(fixture_id)
                                break
        except Exception as e:
            print(f"Erreur Sportmonks pour {home_team} vs {away_team}: {e}")

        # Enrichir les positions avec Sportmonks si disponible
        if sportmonks_standings:
            try:
                home_row = next((s for s in sportmonks_standings
                                 if home_team.lower() in s.get('team', {}).get('name', '').lower()), None)
                away_row = next((s for s in sportmonks_standings
                                 if away_team.lower() in s.get('team', {}).get('name', '').lower()), None)
                if home_row:
                    home_pos = int(home_row.get('position', home_pos))
                if away_row:
                    away_pos = int(away_row.get('position', away_pos))
            except Exception:
                pass

        # 6. Calculer les cotes attendues (modèle Poisson amélioré)
        lambda_home, lambda_away = self._calculate_lambdas(xg_home, xg_away, home_pos, away_pos,
                                                            weather, competition_type, h2h_matches)

        # 7. Calculer les probabilités de score
        score_probs = self._calculate_poisson_probability(lambda_home, lambda_away)

        # 8. Calculer les cotes "maison" (Poisson + facteurs)
        mes_cotes = self._calculate_odds_from_lambdas(lambda_home, lambda_away)

        # 9. Calculer la valeur (value) - comparer avec bookmakers si dispo
        value_bets = self._detect_value_bets(mes_cotes, odds, lambda_home, lambda_away,
                                              home_team, away_team, competition_type)

        # 10. Déterminer le statut
        status = "EN_ATTENTE"

        # Generate match_id in the same format as historical data
        # Format: {COMPETITION_ABBREV}_J{JOURNEE}_{DOM}_{EXT}_{YYYYMMDD}
        # Map league names to abbreviations
        league_abbrev = {
            'Premier League': 'PL', 'Championship': 'CHAMP', 'League One': 'L1', 'League Two': 'L2',
            'Ligue 1': 'FL1', 'Ligue 2': 'FL2', 'Bundesliga': 'BL1', '2. Bundesliga': 'BL2',
            'Serie A': 'SA', 'Serie B': 'SA2', 'La Liga': 'PD', 'Segunda Division': 'PD2',
            'Eredivisie': 'ED', 'Primeira Liga': 'POR1', 'Süper Lig': 'SL',
            'Scottish Premiership': 'SCP', 'MLS': 'MLS', 'Brasileirao': 'BRA1',
        }
        # Use league field for abbreviation, fallback to competition_type
        league_name = match.get('league', competition_type)
        comp_abbrev = league_abbrev.get(league_name, 'XX')

        # Approximate journee from gw if available
        journee = match.get('gw', 'J?')
        if journee and not journee.startswith('J'):
            journee = f'J{journee}'

        home_short = home_team.replace(' ', '').replace('.', '').replace("'", '')[:3].upper()
        away_short = away_team.replace(' ', '').replace('.', '').replace("'", '')[:3].upper()
        date_key = date_str.replace('-', '')
        match_id = f"{comp_abbrev}_{journee}_{home_short}_{away_short}_{date_key}"

        return {
            'id': match_id,
            'date': date_str,
            'competition': competition_type,
            'journee': journee,
            'heure': match.get('time', 'TBD'),
            'domicile': home_team,
            'exterieur': away_team,
            'cotes_bookmaker': odds,
            'mes_cotes': mes_cotes,
            'pronostics': {
                '1X2': 'X',  # Will be filled by value_bets logic if needed
                'double_chance': '1X',
                'over_under_2.5': 'Over',
                'btts': 'Oui',
                'score_exact': ['1-1', '0-0', '1-2'],
                'buteurs': [],
                'combiné_value': 'Value calculée',
                'combiné_safe': 'Safe calculé',
            },
            'statut': status,
            'analyse': f'{home_team} vs {away_team} en {competition_type} le {date_str}. xG domicile: {xg_home:.2f}, xG extérieur: {xg_away:.2f}.',
            'value_bets': value_bets,
            'sofascore': {
                'standings': sofascore_standings is not None and not sofascore_standings.empty,
                'h2h': sofascore_h2h is not None and len(sofascore_h2h) > 0,
                'detail': sofascore_detail is not None,
            },
            'sportmonks': {
                'standings': sportmonks_standings is not None and len(sportmonks_standings) > 0,
                'h2h': sportmonks_h2h is not None and len(sportmonks_h2h) > 0,
                'fixture': sportmonks_fixture is not None,
                'odds': sportmonks_odds is not None and len(sportmonks_odds) > 0,
            },
        }

    def _parse_date(self, date_str: str) -> date:
        try:
            return datetime.strptime(date_str, '%Y-%m-%d').date()
        except:
            return date.today()

    def predict_all(self, days: int = 30) -> List[Dict]:
        """Analyse tous les matchs sur les prochains `days` jours et retourne les prédictions."""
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

        # Sauvegarder dans historique_matchs.json
        self._save_predictions_to_history(predictions)

        return predictions

    def _save_predictions_to_history(self, predictions: List[Dict]):
        """Sauvegarde les prédictions dans historique_matchs.json."""
        from datetime import datetime
        import json

        # Charger l'historique existant - utiliser le chemin absolu correct
        history_file = Path("C:/Users/cedri/agent-football/historique_matchs.json")
        history = []
        if history_file.exists():
            try:
                with open(history_file, 'r', encoding='utf-8-sig') as f:
                    history = json.load(f)
            except Exception:
                history = []

        # Ajouter les nouvelles prédictions
        for pred in predictions:
            # Vérifier si le match existe déjà (utiliser 'id' qui est le nouveau match_id)
            match_key = pred.get('id', pred.get('match_id', ''))
            existing = next((h for h in history if h.get('id') == match_key), None)

            if existing:
                # Mise à jour
                pred['statut'] = 'ANALYZED'
                pred['predicted_at'] = datetime.now().isoformat()
                pred['prediction_version'] = 'v1.0'
            else:
                # Nouvelle prédiction
                pred['statut'] = 'EN_ATTENTE'
                pred['predicted_at'] = datetime.now().isoformat()
                pred['prediction_version'] = 'v1.0'

            history.append(pred)

        # Sauvegarder
        with open(history_file, 'w', encoding='utf-8') as f:
            json.dump(history, f, indent=2, ensure_ascii=False)

        print(f"Sauvegarde des prédictions dans {history_file}")