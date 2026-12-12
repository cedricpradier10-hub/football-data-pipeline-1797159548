#!/usr/bin/env python3
"""
Script principal SPORT ONE - Prédictions de matchs sur 30 jours
Utilise le module API unifié pour analyser tous les matchs et générer des prédictions.
"""

import json
import math
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

# Ajouter le chemin du module
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from data.api_clients.fixtures import FixturesClient
from data.api_clients.odds import OddsClient
from data.api_clients.xg import XGClient
from data.api_clients.weather import WeatherClient
from data.api_clients.h2h import H2HClient
from data.api_clients.standings import StandingsClient


# Mapping championnat -> journee (approximation)
LEAGUE_JOURNEES = {
    'ENG_1_premier-league': 'J14',
    'ENG_2_championship': 'J20',
    'FRA_1_ligue-1': 'J13',
    'FRA_2_ligue-2': 'J19',
    'GER_1_bundesliga': 'J12',
    'GER_2_2-bundesliga': 'J17',
    'ITA_1_serie-a': 'J14',
    'ESP_1_la-liga': 'J15',
    'NED_1_eredivisie': 'J16',
    'POR_1_primeira-liga': 'J14',
    'TUR_1_super-lig': 'J14',
    'SCO_1_premiership': 'J14',
    'USA_1_mls': 'J34',
    'BRA_1_serie-a': 'J34',
    'UEFA_1_champions-league': 'J6',
    'UEFA_1_europa-league': 'J6',
    'UEFA_1_conference-league': 'J6',
}

# Abbréviations de compétition pour les IDs
COMPETITION_ABBREV = {
    'Premier League': 'PL',
    'Championship': 'CHAMP',
    'League One': 'L1',
    'League Two': 'L2',
    'Ligue 1': 'FL1',
    'Ligue 2': 'FL2',
    'Bundesliga': 'BL1',
    '2. Bundesliga': 'BL2',
    'Serie A': 'SA',
    'Serie B': 'SA2',
    'La Liga': 'PD',
    'Segunda Division': 'PD2',
    'Eredivisie': 'ED',
    'Eerste Divisie': 'ED2',
    'Primeira Liga': 'POR1',
    'Süper Lig': 'SL',
    'Scottish Premiership': 'SCP',
    'Champions League': 'UCL',
    'Europa League': 'UEL',
    'Conference League': 'UECL',
    'FA Cup': 'FAC',
    'EFL Cup': 'EFLC',
    'DFB-Pokal': 'DFB',
    'Coppa Italia': 'CDI',
    'Copa del Rey': 'CDR',
    'Taca de Portugal': 'TCP',
    'KNVB Beker': 'KNVB',
    'Scottish Cup': 'SCOTC',
    'MLS': 'MLS',
    'Brasileirao': 'BRA1',
}

# Competitions cibles (celles demandées par l'utilisateur) - utilise les noms de ligue réels
TARGET_COMPETITIONS = {
    'Premier League', 'Ligue 1', 'Ligue 2', 'Bundesliga', '2. Bundesliga',
    'Serie A', 'Serie B', 'La Liga', 'Segunda Division',
    'Eredivisie', 'Primeira Liga', 'Süper Lig', 'Scottish Premiership',
    'Champions League', 'Europa League', 'Conference League',
    'FA Cup', 'EFL Cup', 'DFB-Pokal', 'Coppa Italia', 'Copa del Rey',
    'Taca de Portugal', 'KNVB Beker', 'Scottish Cup',
    'MLS', 'Brasileirao',
}


def compute_home_odds(xg_home, xg_away, home_pos, away_pos, home_form, away_form,
                      h2h_home_wins, h2h_total, weather_temp, competition_name):
    """
    Calcule les cotes 'maison' basées sur Poisson + xG + forme + H2H + météo + enjeu.
    Retourne cotes 1, X, 2, over_2.5, under_2.5.
    """
    # Facteur domicile (avantage terrain)
    home_adv = 1.0 + 0.15  # +15% pour le domicile

    # Ajustement par position classement (enjeu)
    pos_factor = 1.0
    if home_pos and away_pos:
        pos_diff = away_pos - home_pos  # positif si domicile mieux classé
        pos_factor = 1.0 + (pos_diff * 0.02)  # +2% par position d'écart

    # Ajustement par forme
    form_factor = 1.0
    if home_form and away_form:
        form_factor = 1.0 + ((home_form - away_form) * 0.05)

    # Ajustement par H2H
    h2h_factor = 1.0
    if h2h_total > 0:
        h2h_win_rate = h2h_home_wins / h2h_total
        h2h_factor = 1.0 + ((h2h_win_rate - 0.5) * 0.3)

    # Ajustement par météo (chaleur/froid affecte le jeu)
    weather_factor = 1.0
    if weather_temp and weather_temp > 25:
        weather_factor = 0.95  # chaleur = moins de buts
    elif weather_temp and weather_temp < 5:
        weather_factor = 1.05  # froid = plus d'erreurs

    # Facteur coupe (plus imprévisible)
    cup_factor = 1.0
    cup_keywords = ['cup', 'coupe', 'pokal', 'coppa', 'copa', 'beker', 'taca']
    if any(kw in competition_name.lower() for kw in cup_keywords):
        cup_factor = 1.1  # plus d'imprévisibilité

    # Calcul des lambda Poisson
    base_home = xg_home * home_adv * pos_factor * form_factor * h2h_factor * cup_factor * weather_factor
    base_away = xg_away * pos_factor * form_factor * weather_factor

    # Probabilités simplifiées 1X2
    p_home = base_home / (base_home + base_away)
    p_away = base_away / (base_home + base_away)
    p_draw = max(0.15, 0.30 - abs(base_home - base_away) * 0.3)

    # Normalisation
    total = p_home + p_draw + p_away
    p_home /= total
    p_draw /= total
    p_away /= total

    # Cotes avec marge bookmaker (5%)
    margin = 1.05
    c1 = margin / p_home
    cx = margin / p_draw
    c2 = margin / p_away

    # Over/Under 2.5
    total_goals = base_home + base_away
    p_over = 1.0 if total_goals > 2.5 else 0.4
    p_under = 1.0 - p_over
    p_over = max(0.3, min(0.7, p_over))
    p_under = max(0.3, min(0.7, p_under))
    c_over = margin / p_over
    c_under = margin / p_under

    return {
        '1': round(c1, 2),
        'X': round(cx, 2),
        '2': round(c2, 2),
        'over_2.5': round(c_over, 2),
        'under_2.5': round(c_under, 2),
    }


def determine_pronostics(mes_cotes, cotes_bookmaker, competition_type):
    """Détermine les pronostics basés sur les cotes."""
    pronostics = {}

    # 1X2
    c1 = mes_cotes.get('1', 2.0)
    cx = mes_cotes.get('X', 3.0)
    c2 = mes_cotes.get('2', 2.0)

    book_c1 = cotes_bookmaker.get('1', c1) if cotes_bookmaker else c1
    book_c2 = cotes_bookmaker.get('2', c2) if cotes_bookmaker else c2

    if c1 < c2 * 0.8:
        pronostics['1X2'] = '1'
    elif c2 < c1 * 0.8:
        pronostics['1X2'] = '2'
    else:
        pronostics['1X2'] = 'X'

    # Double chance
    if pronostics['1X2'] == '1':
        pronostics['double_chance'] = '1X'
    elif pronostics['1X2'] == '2':
        pronostics['double_chance'] = 'X2'
    else:
        pronostics['double_chance'] = '1X'

    # Over/Under
    c_over = mes_cotes.get('over_2.5', 1.8)
    if c_over < 1.75:
        pronostics['over_under_2.5'] = 'Over'
    elif c_over > 2.10:
        pronostics['over_under_2.5'] = 'Under'
    else:
        pronostics['over_under_2.5'] = 'Over'

    # BTTS
    if 'Coupe' in competition_type:
        pronostics['btts'] = 'Oui'
    else:
        pronostics['btts'] = 'Oui'

    # Scores exacts
    if pronostics['1X2'] == '1':
        pronostics['score_exact'] = [f"2-0", f"2-1", f"1-0"]
    elif pronostics['1X2'] == '2':
        pronostics['score_exact'] = [f"0-2", f"1-2", f"0-3"]
    else:
        pronostics['score_exact'] = [f"1-1", f"0-0", f"1-2"]

    # Buteurs (générique)
    pronostics['buteurs'] = []

    # Combinés
    pronostics['combiné_value'] = f"{pronostics['1X2']} + {pronostics['over_under_2.5'].lower()} 2.5 — Value calculée"
    pronostics['combiné_safe'] = f"{pronostics['double_chance']} + {pronostics['btts'].lower()}"

    return pronostics


def generate_analysis(home_team, away_team, competition_name, mes_cotes, cotes_bookmaker,
                      xg_home, xg_away, home_pos, away_pos, h2h_matches, weather, date_str):
    """Génère l'analyse textuelle du match."""
    lines = []

    # Contexte compétition
    lines.append(f"{home_team} vs {away_team} en {competition_name} le {date_str}.")

    # Classement
    if home_pos and away_pos:
        lines.append(f"{home_team} classé {home_pos}e vs {away_team} classé {away_pos}e.")

    # xG
    lines.append(f"xG domicile: {xg_home:.2f}, xG extérieur: {xg_away:.2f}.")

    # H2H
    if h2h_matches:
        home_wins = sum(1 for m in h2h_matches if m.get('home_team') == home_team and m.get('home_score') and m.get('away_score') and m['home_score'] > m['away_score'])
        lines.append(f"H2H récent: {home_wins} victoires domicile sur {len(h2h_matches)} rencontres.")

    # Météo
    if weather.get('temperature_c'):
        lines.append(f"Météo: {weather['temperature_c']}°C, {weather['condition']}.")

    # Value
    book_c1 = cotes_bookmaker.get('1', mes_cotes['1']) if cotes_bookmaker else mes_cotes['1']
    my_c1 = mes_cotes['1']
    if book_c1 and my_c1 > book_c1 * 1.1:
        lines.append(f"Value sur {home_team}: ma cote {my_c1} vs bookmaker {book_c1} (+{((my_c1/book_c1)-1)*100:.0f}%).")

    return ' '.join(lines)


def main():
    print("=== SPORT ONE - Prédictions de matchs sur 30 jours ===")

    # Initialiser les clients
    fixtures_client = FixturesClient()
    odds_client = OddsClient()
    xg_client = XGClient()
    weather_client = WeatherClient()
    h2h_client = H2HClient()
    standings_client = StandingsClient()

    # Récupérer tous les matchs sur 30 jours
    all_matches = fixtures_client.get_fixtures(days=30)
    print(f"Total matchs récupérés: {len(all_matches)}")

    # Filtrer pour ne garder que les matchs à partir du 2026-12-05
    start_date = date(2026, 12, 5)
    upcoming = [m for m in all_matches if datetime.strptime(m['date'], '%Y-%m-%d').date() >= start_date]
    print(f"Matchs à partir du 2026-12-05: {len(upcoming)}")

    # Charger l'historique existant
    history_file = Path("C:/Users/cedri/agent-football/historique_matchs.json")
    print(f"Fichier historique: {history_file}")

    if history_file.exists():
        try:
            with open(history_file, 'r', encoding='utf-8') as f:
                history = json.load(f)
            print(f"Historique chargé: {len(history)} matchs existants")
        except Exception as e:
            print(f"Erreur chargement historique: {e}")
            history = []
    else:
        history = []

    # Index des IDs existants
    existing_ids = {h.get('id') for h in history if h.get('id')}

    # Analyser chaque match
    new_predictions = []

    for m in upcoming:
        date_str = m['date']
        home_team = m['home_team']
        away_team = m['away_team']
        league_key = m['source_league_key']
        competition_type = m['competition_type']

        # Filtrer : seulement les compétitions cibles
        league_name = m['league']
        competition_name = league_name  # Utiliser le nom de ligue réel
        if competition_name not in TARGET_COMPETITIONS:
            continue

        # Générer un ID unique : {COMPETITION}_J{JOURNEE}_{DOM}_{EXT}_{YYYYMMDD}
        date_key = date_str.replace('-', '')
        comp_abbr = COMPETITION_ABBREV.get(competition_name, 'XX')
        journee = LEAGUE_JOURNEES.get(league_key, 'J?')
        home_short = home_team.replace(' ', '').replace('.', '').replace("'", '')[:3].upper()
        away_short = away_team.replace(' ', '').replace('.', '').replace("'", '')[:3].upper()
        match_id = f"{comp_abbr}_{journee}_{home_short}_{away_short}_{date_str.replace('-', '')}"

        # Vérifier si déjà présent
        if match_id in existing_ids:
            continue

        # Récupérer les cotes bookmakers
        cotes_bookmaker = odds_client.get_odds(home_team, away_team, league_key) or {}

        # Récupérer xG
        xg_data = xg_client.get_xg(home_team, away_team, league_key)
        xg_home = float(xg_data['xG_home']) if xg_data and xg_data.get('xG_home') else 1.5
        xg_away = float(xg_data['xG_away']) if xg_data and xg_data.get('xG_away') else 1.5

        # Récupérer classements
        standings = standings_client.get_standings(league_key)
        home_pos = None
        away_pos = None
        if home_team in standings:
            home_pos = standings[home_team]['position']
        if away_team in standings:
            away_pos = standings[away_team]['position']

        # Récupérer H2H
        h2h_matches = h2h_client.get_h2h(home_team, away_team, league_key)

        # Météo (utiliser une ville par défaut basée sur le championnat)
        city_map = {
            'ENG_1_premier-league': 'London',
            'FRA_1_ligue-1': 'Paris',
            'GER_1_bundesliga': 'Munich',
            'ITA_1_serie-a': 'Rome',
            'ESP_1_la-liga': 'Madrid',
            'NED_1_eredivisie': 'Amsterdam',
            'POR_1_primeira-liga': 'Lisbon',
            'TUR_1_super-lig': 'Istanbul',
            'USA_1_mls': 'New York',
            'BRA_1_serie-a': 'Sao Paulo',
        }
        city = city_map.get(league_key, 'London')
        match_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        weather = weather_client.get_weather(city, match_date)

        # Calculer mes cotes
        mes_cotes = compute_home_odds(
            xg_home=xg_home,
            xg_away=xg_away,
            home_pos=home_pos,
            away_pos=away_pos,
            home_form=None,
            away_form=None,
            h2h_home_wins=0,
            h2h_total=len(h2h_matches),
            weather_temp=weather.get('temperature_c'),
            competition_name=league_name,
        )

        # Déterminer pronostics
        pronostics = determine_pronostics(mes_cotes, cotes_bookmaker, league_name)

        # Générer analyse
        analyse = generate_analysis(
            home_team=home_team,
            away_team=away_team,
            competition_name=league_name,
            mes_cotes=mes_cotes,
            cotes_bookmaker=cotes_bookmaker,
            xg_home=xg_home,
            xg_away=xg_away,
            home_pos=home_pos,
            away_pos=away_pos,
            h2h_matches=h2h_matches,
            weather=weather,
            date_str=date_str,
        )

        # Construire l'entrée
        entry = {
            "id": match_id,
            "date": date_str,
            "competition": league_name,
            "journee": LEAGUE_JOURNEES.get(league_key, 'J?'),
            "heure": m.get('time', 'TBD'),
            "domicile": home_team,
            "exterieur": away_team,
            "cotes_bookmaker": cotes_bookmaker,
            "mes_cotes": mes_cotes,
            "pronostics": pronostics,
            "statut": "EN_ATTENTE",
            "analyse": analyse,
        }

        new_predictions.append(entry)
        existing_ids.add(match_id)

    print(f"Nouveaux matchs analysés: {len(new_predictions)}")

    # Ajouter à l'historique
    history.extend(new_predictions)

    # Sauvegarder
    with open(history_file, 'w', encoding='utf-8') as f:
        json.dump(history, f, indent=2, ensure_ascii=False)

    print(f"Historique sauvegardé: {len(history)} matchs total")

    # Résumé par compétition
    comp_counts = {}
    for p in new_predictions:
        comp = p['competition']
        comp_counts[comp] = comp_counts.get(comp, 0) + 1

    print("\nRépartition des nouvelles prédictions:")
    for comp, count in sorted(comp_counts.items()):
        print(f"  {comp}: {count}")


if __name__ == '__main__':
    main()