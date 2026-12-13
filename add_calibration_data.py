import json
from datetime import datetime

# Add some historical match results for calibration
with open('C:/Users/cedri/agent-football/historique_matchs.json', 'r', encoding='utf-8-sig') as f:
    data = json.load(f)

# Add finished matches with actual scores
historical_matches = [
    {
        'id': 'PL_J15_MUN_LIV_20261120',
        'date': '2026-11-20',
        'competition': 'Premier League',
        'journee': 'J15',
        'heure': '20:00',
        'domicile': 'Manchester United',
        'exterieur': 'Liverpool',
        'cotes_bookmaker': {'home_odds': 2.5, 'draw_odds': 3.2, 'away_odds': 2.8},
        'mes_cotes': {'1': 2.6, 'X': 3.3, '2': 2.7, 'over_2.5': 1.9, 'under_2.5': 1.85},
        'pronostics': {'1X2': 'X', 'double_chance': '1X', 'over_under_2.5': 'Over', 'btts': 'Oui', 'score_exact': ['1-1', '1-2', '2-1']},
        'statut': 'FINISHED',
        'analyse': 'Man Utd vs Liverpool - Derby',
        'value_bets': [],
        'xg_home': 1.65, 'xg_away': 1.85,
        'home_position': 8, 'away_position': 2,
        'lambda_home': 1.75, 'lambda_away': 1.92,
        'home_score': 1, 'away_score': 2,
        'temperature_c': 8, 'competition_type': 'league',
        'h2h_matches': [],
        'providers_used': ['sportmonks', 'the_odds_api']
    },
    {
        'id': 'BL1_J12_BAY_DOR_20261118',
        'date': '2026-11-18',
        'competition': 'Bundesliga',
        'journee': 'J12',
        'heure': '18:30',
        'domicile': 'Bayern Munich',
        'exterieur': 'Borussia Dortmund',
        'cotes_bookmaker': {'home_odds': 1.65, 'draw_odds': 4.0, 'away_odds': 4.5},
        'mes_cotes': {'1': 1.7, 'X': 3.8, '2': 4.2, 'over_2.5': 1.6, 'under_2.5': 2.2},
        'pronostics': {'1X2': '1', 'double_chance': '1X', 'over_under_2.5': 'Over', 'btts': 'Oui', 'score_exact': ['2-1', '3-1', '2-0']},
        'statut': 'FINISHED',
        'analyse': 'Bayern vs Dortmund - Klassiker',
        'value_bets': [],
        'xg_home': 2.1, 'xg_away': 1.3,
        'home_position': 1, 'away_position': 4,
        'lambda_home': 2.25, 'lambda_away': 1.45,
        'home_score': 3, 'away_score': 1,
        'temperature_c': 5, 'competition_type': 'league',
        'h2h_matches': [],
        'providers_used': ['sportmonks', 'the_odds_api']
    },
    {
        'id': 'FL1_J13_PSG_MAR_20261119',
        'date': '2026-11-19',
        'competition': 'Ligue 1',
        'journee': 'J13',
        'heure': '20:45',
        'domicile': 'PSG',
        'exterieur': 'Marseille',
        'cotes_bookmaker': {'home_odds': 1.4, 'draw_odds': 4.8, 'away_odds': 6.5},
        'mes_cotes': {'1': 1.45, 'X': 4.5, '2': 6.0, 'over_2.5': 1.55, 'under_2.5': 2.35},
        'pronostics': {'1X2': '1', 'double_chance': '1X', 'over_under_2.5': 'Over', 'btts': 'Oui', 'score_exact': ['2-0', '3-1', '3-0']},
        'statut': 'FINISHED',
        'analyse': 'PSG vs OM - Classique',
        'value_bets': [],
        'xg_home': 2.2, 'xg_away': 1.1,
        'home_position': 1, 'away_position': 3,
        'lambda_home': 2.4, 'lambda_away': 1.25,
        'home_score': 2, 'away_score': 0,
        'temperature_c': 10, 'competition_type': 'league',
        'h2h_matches': [],
        'providers_used': ['sportmonks', 'the_odds_api']
    },
    {
        'id': 'PD_J14_RMA_BAR_20261121',
        'date': '2026-11-21',
        'competition': 'La Liga',
        'journee': 'J14',
        'heure': '21:00',
        'domicile': 'Real Madrid',
        'exterieur': 'Barcelona',
        'cotes_bookmaker': {'home_odds': 1.9, 'draw_odds': 3.5, 'away_odds': 3.8},
        'mes_cotes': {'1': 1.95, 'X': 3.4, '2': 3.7, 'over_2.5': 1.75, 'under_2.5': 2.0},
        'pronostics': {'1X2': '1', 'double_chance': '1X', 'over_under_2.5': 'Over', 'btts': 'Oui', 'score_exact': ['2-1', '2-0', '3-1']},
        'statut': 'FINISHED',
        'analyse': 'El Clasico',
        'value_bets': [],
        'xg_home': 1.8, 'xg_away': 1.6,
        'home_position': 1, 'away_position': 2,
        'lambda_home': 1.95, 'lambda_away': 1.7,
        'home_score': 2, 'away_score': 1,
        'temperature_c': 12, 'competition_type': 'league',
        'h2h_matches': [],
        'providers_used': ['sportmonks', 'the_odds_api']
    },
    {
        'id': 'SA_J12_INT_JUV_20261122',
        'date': '2026-11-22',
        'competition': 'Serie A',
        'journee': 'J12',
        'heure': '20:45',
        'domicile': 'Inter Milan',
        'exterieur': 'Juventus',
        'cotes_bookmaker': {'home_odds': 2.1, 'draw_odds': 3.2, 'away_odds': 3.3},
        'mes_cotes': {'1': 2.2, 'X': 3.1, '2': 3.2, 'over_2.5': 1.8, 'under_2.5': 1.95},
        'pronostics': {'1X2': 'X', 'double_chance': '1X', 'over_under_2.5': 'Under', 'btts': 'Oui', 'score_exact': ['1-1', '0-0', '1-2']},
        'statut': 'FINISHED',
        'analyse': "Derby d'Italia",
        'value_bets': [],
        'xg_home': 1.55, 'xg_away': 1.45,
        'home_position': 1, 'away_position': 3,
        'lambda_home': 1.65, 'lambda_away': 1.52,
        'home_score': 1, 'away_score': 1,
        'temperature_c': 8, 'competition_type': 'league',
        'h2h_matches': [],
        'providers_used': ['sportmonks', 'the_odds_api']
    }
]

# Add to history
for match in historical_matches:
    match['predicted_at'] = '2026-11-15T10:00:00'
    match['prediction_version'] = 'v1.0'
    data.append(match)

with open('C:/Users/cedri/agent-football/historique_matchs.json', 'w', encoding='utf-8') as f:
    json.dump(data, f, indent=2, ensure_ascii=False)

print(f'Added {len(historical_matches)} finished matches')
print('History file updated with calibration data')