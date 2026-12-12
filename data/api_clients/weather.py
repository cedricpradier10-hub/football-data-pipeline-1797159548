"""
WeatherClient - Récupération météo via OpenWeatherMap
Avec fallback sur des valeurs par défaut si API indisponible.
"""

import os
from datetime import date, datetime
from typing import Dict, Optional
import requests


class WeatherClient:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv('OPENWEATHERMAP_API_KEY', '')
        self.base_url = "https://api.openweathermap.org/data/2.5/weather"
        self._cache: Dict[str, Dict] = {}

    def get_weather(self, city: str, match_date: Optional[date] = None) -> Dict:
        """
        Retourne la météo pour une ville à une date donnée.
        Retourne des valeurs par défaut si l'API est indisponible.
        """
        cache_key = f"{city}|{match_date}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        result = {
            'city': city,
            'temperature_c': None,
            'humidity_percent': None,
            'condition': 'unknown',
            'wind_speed_kmh': None,
            'source': 'default',
        }

        if not self.api_key:
            self._cache[cache_key] = result
            return result

        try:
            params = {
                'q': city,
                'appid': self.api_key,
                'units': 'metric',
            }
            resp = requests.get(self.base_url, params=params, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                result = {
                    'city': city,
                    'temperature_c': round(data.get('main', {}).get('temp', 0), 1),
                    'humidity_percent': data.get('main', {}).get('humidity'),
                    'condition': data.get('weather', [{}])[0].get('description', 'unknown'),
                    'wind_speed_kmh': round(data.get('wind', {}).get('speed', 0) * 3.6, 1),
                    'source': 'openweathermap',
                }
        except Exception:
            pass

        self._cache[cache_key] = result
        return result