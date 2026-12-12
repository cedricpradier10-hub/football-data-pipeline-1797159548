#!/usr/bin/env python3
"""
Football Data Pipeline - Alert System
Telegram & Discord notifications for value bets, match events, xG anomalies
"""

import os
import json
import logging
import requests
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict
from abc import ABC, abstractmethod

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from database import DatabaseManager

logger = logging.getLogger(__name__)


@dataclass
class Alert:
    id: str
    type: str
    priority: str
    title: str
    message: str
    data: Dict[str, Any]
    timestamp: str
    league: str
    season: str


class AlertChannel(ABC):
    @abstractmethod
    def send(self, alert: Alert) -> bool:
        pass

    @abstractmethod
    def test(self) -> bool:
        pass


class TelegramChannel(AlertChannel):
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.base_url = f"https://api.telegram.org/bot{bot_token}"

    def send(self, alert: Alert) -> bool:
        try:
            emoji_map = {
                'value_bet': '💰', 'match_start': '⚽', 'goal': '⚽',
                'xg_anomaly': '📊', 'elo_milestone': '📈'
            }
            emoji = emoji_map.get(alert.type, '🔔')

            priority_emoji = {'low': '🟢', 'medium': '🟡', 'high': '🟠', 'critical': '🔴'}
            p_emoji = priority_emoji.get(alert.priority, '⚪')

            message = f"{emoji} <b>{alert.title}</b> {p_emoji}\n\n{alert.message}"
            if alert.data:
                message += f"\n\n<code>{json.dumps(alert.data, indent=2, default=str)}</code>"

            payload = {
                'chat_id': self.chat_id, 'text': message, 'parse_mode': 'HTML',
                'disable_web_page_preview': True
            }
            resp = requests.post(f"{self.base_url}/sendMessage", json=payload, timeout=10)
            if resp.status_code == 200:
                logger.info(f"Telegram alert sent: {alert.id}")
                return True
            else:
                logger.error(f"Telegram send failed: {resp.status_code} - {resp.text}")
                return False
        except Exception as e:
            logger.error(f"Telegram send error: {e}")
            return False

    def test(self) -> bool:
        try:
            resp = requests.get(f"{self.base_url}/getMe", timeout=10)
            return resp.status_code == 200
        except:
            return False


class DiscordChannel(AlertChannel):
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    def send(self, alert: Alert) -> bool:
        try:
            color_map = {'low': 0x28a745, 'medium': 0xffc107, 'high': 0xfd7e14, 'critical': 0xdc3545}
            color = color_map.get(alert.priority, 0x6c757d)

            title_emoji = {'value_bet': '💰', 'match_start': '⚽', 'goal': '⚽',
                           'xg_anomaly': '📊', 'elo_milestone': '📈'}
            emoji = title_emoji.get(alert.type, '🔔')

            embed = {
                'title': f"{emoji} {alert.title}", 'description': alert.message,
                'color': color, 'timestamp': alert.timestamp,
                'fields': [
                    {'name': 'League', 'value': alert.league, 'inline': True},
                    {'name': 'Season', 'value': alert.season, 'inline': True},
                    {'name': 'Priority', 'value': alert.priority.upper(), 'inline': True}
                ],
                'footer': {'text': 'Football Analytics Pipeline'}
            }

            if alert.data:
                for key, value in list(alert.data.items())[:5]:
                    embed['fields'].append({
                        'name': key.replace('_', ' ').title(),
                        'value': str(value), 'inline': True
                    })

            payload = {'embeds': [embed], 'username': 'Football Bot'}
            resp = requests.post(self.webhook_url, json=payload, timeout=10)
            if resp.status_code in (200, 204):
                logger.info(f"Discord alert sent: {alert.id}")
                return True
            else:
                logger.error(f"Discord send failed: {resp.status_code} - {resp.text}")
                return False
        except Exception as e:
            logger.error(f"Discord send error: {e}")
            return False

    def test(self) -> bool:
        try:
            resp = requests.post(self.webhook_url, json={'content': 'Test'}, timeout=10)
            return resp.status_code in (200, 204)
        except:
            return False


class AlertManager:
    def __init__(self, config_path: str = "config/alerts.yaml"):
        self.config_path = Path(config_path)
        self.channels: List[AlertChannel] = []
        self.sent_alerts: Dict[str, datetime] = {}
        self.dedup_window = timedelta(hours=6)
        self._load_config()

    def _load_config(self):
        if not self.config_path.exists():
            logger.warning(f"Alert config not found: {self.config_path}")
            return
        try:
            import yaml
            with open(self.config_path, 'r') as f:
                config = yaml.safe_load(f)
            for channel_config in config.get('channels', []):
                if not channel_config.get('enabled', True):
                    continue
                ch_type = channel_config['type']
                if ch_type == 'telegram':
                    self.channels.append(TelegramChannel(
                        channel_config['bot_token'], channel_config['chat_id']))
                elif ch_type == 'discord':
                    self.channels.append(DiscordChannel(channel_config['webhook_url']))
            self.dedup_window = timedelta(hours=config.get('dedup_hours', 6))
            logger.info(f"Loaded {len(self.channels)} alert channels")
        except Exception as e:
            logger.error(f"Failed to load alert config: {e}")

    def _dedup_key(self, alert: Alert) -> str:
        return f"{alert.type}:{alert.league}:{alert.season}:{json.dumps(alert.data, sort_keys=True)}"

    def _is_duplicate(self, alert: Alert) -> bool:
        key = self._dedup_key(alert)
        if key in self.sent_alerts:
            if datetime.now() - self.sent_alerts[key] < self.dedup_window:
                return True
        return False

    def _mark_sent(self, alert: Alert):
        self.sent_alerts[self._dedup_key(alert)] = datetime.now()

    def send(self, alert: Alert) -> int:
        if self._is_duplicate(alert):
            logger.debug(f"Duplicate alert suppressed: {alert.id}")
            return 0
        sent = 0
        for channel in self.channels:
            try:
                if channel.send(alert):
                    sent += 1
            except Exception as e:
                logger.error(f"Channel {channel.__class__.__name__} failed: {e}")
        if sent > 0:
            self._mark_sent(alert)
        return sent

    def test_all(self) -> Dict[str, bool]:
        results = {}
        for channel in self.channels:
            name = channel.__class__.__name__
            try:
                results[name] = channel.test()
            except Exception as e:
                logger.error(f"Test failed for {name}: {e}")
                results[name] = False
        return results


class ValueBetAlertGenerator:
    def __init__(self, db: DatabaseManager, min_edge: float = 0.05):
        self.db = db
        self.min_edge = min_edge

    def check(self, league: str = None, season: str = None) -> List[Alert]:
        alerts = []
        vb_result = self.db.get_value_bets(min_edge=self.min_edge, league=league, season=season)
        for _, row in vb_result.data.iterrows():
            outcome_map = {'H': 'Home Win', 'D': 'Draw', 'A': 'Away Win'}
            outcome_name = outcome_map.get(row['outcome'], row['outcome'])
            alert = Alert(
                id=f"vb_{row['match_id']}_{row['outcome']}",
                type='value_bet', priority='high' if row['edge'] > 0.10 else 'medium',
                title=f"Value Bet: {row['match']} - {outcome_name}",
                message=(
                    f"🎯 <b>Edge: {row['edge']:.1%}</b>\n"
                    f"Model: {row['model_prob']:.1%} | Book: {row['implied_prob']:.1%}\n"
                    f"Fair Odds: {row['fair_odds']:.2f} | Book: {row['book_odds']:.2f}\n"
                    f"xG: {row.get('xG_home', 'N/A')}-{row.get('xG_away', 'N/A')}"
                ),
                data={'match_id': row['match_id'], 'match': row['match'],
                      'outcome': row['outcome'], 'edge': row['edge'],
                      'model_prob': row['model_prob'], 'book_odds': row['book_odds'],
                      'fair_odds': row['fair_odds']},
                timestamp=datetime.utcnow().isoformat(),
                league=row['league'], season=row['season']
            )
            alerts.append(alert)
        return alerts


class MatchStartAlertGenerator:
    def __init__(self, db: DatabaseManager, hours_ahead: int = 2):
        self.db = db
        self.hours_ahead = hours_ahead

    def check(self, league: str = None, season: str = None) -> List[Alert]:
        alerts = []
        cutoff = datetime.utcnow() + timedelta(hours=self.hours_ahead)
        sql = """SELECT * FROM matches
            WHERE date > ? AND date < ? AND home_score IS NULL"""
        params = [datetime.utcnow().date().isoformat(), cutoff.date().isoformat()]
        if league: sql += " AND league = ?"; params.append(league)
        if season: sql += " AND season = ?"; params.append(season)
        sql += " ORDER BY date LIMIT 50"
        matches = self.db.execute(sql, tuple(params)).data
        for _, row in matches.iterrows():
            alert = Alert(
                id=f"ms_{row['match_id']}", type='match_start', priority='low',
                title=f"Match Starting Soon: {row['home_team']} vs {row['away_team']}",
                message=(f"🕐 Kickoff: {row['date']}\n"
                         f"🏟️ {row.get('stadium', 'TBD')}\n"
                         f"xG: {row.get('xG_home', 'N/A')}-{row.get('xG_away', 'N/A')}\n"
                         f"Odds: {row.get('odds_home', 'N/A')}/{row.get('odds_draw', 'N/A')}/{row.get('odds_away', 'N/A')}"),
                data={'match_id': row['match_id'], 'home_team': row['home_team'],
                      'away_team': row['away_team'], 'date': row['date'],
                      'odds': {'home': row.get('odds_home'), 'draw': row.get('odds_draw'),
                               'away': row.get('odds_away')}},
                timestamp=datetime.utcnow().isoformat(),
                league=row['league'], season=row['season']
            )
            alerts.append(alert)
        return alerts


class EloMilestoneAlertGenerator:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def check(self, league: str = None, season: str = None) -> List[Alert]:
        alerts = []
        sql = """SELECT m.*,
                   ABS(m.elo_home_pre - LAG(m.elo_home_pre) OVER (PARTITION BY m.home_team ORDER BY m.date)) as home_elo_change,
                   ABS(m.elo_away_pre - LAG(m.elo_away_pre) OVER (PARTITION BY m.away_team ORDER BY m.date)) as away_elo_change
            FROM matches m
            WHERE m.elo_home_pre IS NOT NULL AND m.elo_away_pre IS NOT NULL"""
        params = []
        if league: sql += " AND m.league = ?"; params.append(league)
        if season: sql += " AND m.season = ?"; params.append(season)
        sql += " ORDER BY m.date DESC LIMIT 100"
        try:
            changes = self.db.execute(sql, tuple(params)).data
            for _, row in changes.iterrows():
                for team, elo, change, venue in [
                    (row['home_team'], row['elo_home_pre'], row['home_elo_change'], 'home'),
                    (row['away_team'], row['elo_away_pre'], row['away_elo_change'], 'away')
                ]:
                    if pd.notna(change) and change >= 50:
                        alert = Alert(
                            id=f"elo_{row['match_id']}_{team}", type='elo_milestone', priority='medium',
                            title=f"Elo Swing: {team} {change:+.0f} pts",
                            message=f"{team} Elo changed by {change:+.0f} ({venue}) to {elo:.0f}",
                            data={'team': team, 'elo': elo, 'change': change, 'venue': venue},
                            timestamp=datetime.utcnow().isoformat(),
                            league=row['league'], season=row['season']
                        )
                        alerts.append(alert)
        except Exception as e:
            logger.warning(f"Elo milestone check failed: {e}")
        return alerts


class AlertScheduler:
    def __init__(self, manager: AlertManager, db: DatabaseManager):
        self.manager = manager
        self.db = db
        self.generators = [
            ValueBetAlertGenerator(db, min_edge=0.05),
            MatchStartAlertGenerator(db, hours_ahead=2),
            EloMilestoneAlertGenerator(db)
        ]

    def run_checks(self, league: str = None, season: str = None) -> Dict[str, int]:
        results = {}
        for gen in self.generators:
            try:
                alerts = gen.check(league, season)
                sent = 0
                for alert in alerts:
                    sent += self.manager.send(alert)
                results[gen.__class__.__name__] = sent
                logger.info(f"{gen.__class__.__name__}: {len(alerts)} alerts, {sent} sent")
            except Exception as e:
                logger.error(f"{gen.__class__.__name__} failed: {e}")
                results[gen.__class__.__name__] = 0
        return results


def create_alert_config_template(path: str = "config/alerts.yaml"):
    template = """# Football Analytics - Alert Configuration
# Copy to config/alerts.yaml and fill in your credentials

channels:
  - type: telegram
    enabled: true
    bot_token: "YOUR_BOT_TOKEN_FROM_BOTFATHER"
    chat_id: "YOUR_CHAT_ID"

  - type: discord
    enabled: true
    webhook_url: "https://discord.com/api/webhooks/YOUR_WEBHOOK_URL"

dedup_hours: 6
value_bet_min_edge: 0.05
match_start_hours_ahead: 2
elo_swing_threshold: 50
"""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(template)
    print(f"Created template: {path}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Football Alerts")
    parser.add_argument("--create-config", action="store_true")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--league", type=str)
    parser.add_argument("--season", type=str)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)

    if args.create_config:
        create_alert_config_template()
    else:
        manager = AlertManager()
        db = DatabaseManager()
        if args.test:
            print("Testing channels...")
            results = manager.test_all()
            for name, ok in results.items():
                print(f"  {name}: {'[OK]' if ok else '[FAIL]'}")
        elif args.run:
            print("Running alert checks...")
            scheduler = AlertScheduler(manager, db)
            results = scheduler.run_checks(args.league, args.season)
            print(f"Results: {results}")
        else:
            parser.print_help()