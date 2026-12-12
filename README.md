# Football Data Pipeline

Unified ingestion pipeline combining **4 free football data sources** for the 2026/27 season with historical depth, xG/elo enrichment, and automated daily updates.

## 📊 Data Sources

| Source | Ligues | Période | Format | Spécialité |
|--------|--------|---------|--------|------------|
| **[open-matchday](https://github.com/oladeeayo/open-matchday)** | 75 | 2026/27 | CSV | Résultats, fixtures, buts minute par minute |
| **[football-data.co.uk](https://football-data.co.uk)** | 11 pays + extras | **1993→2027** | CSV/Excel | **Historique 30 ans + cotes Pinnacle/Bet365** |
| **[football-charts MCP](https://www.football-charts.com/dataset)** | 98 | 2023-2026 | API/MCP | **Live + goal timing** (25 req/jour gratuit) |
| **[soccerdata](https://pypi.org/project/soccerdata/)** | Multi-source | Via sources | Python | **xG, xGA, Elo, market values** (FBref/Understat/ClubElo) |

## 🚀 Quick Start

```bash
# Clone & setup
git clone <this-repo>
cd football-data-pipeline
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install soccerdata  # for xG/Elo enrichment

# Run once manually
python -m src.ingest --sources open_matchday football_data_co_uk football_charts_mcp

# Output: data/processed/matches_latest.parquet + .csv
```

## 📁 Project Structure

```
football-data-pipeline/
├── config/
│   └── sources.yaml          # All source configuration
├── src/
│   └── ingest.py             # Main pipeline (run: python -m src.ingest)
├── scripts/
│   └── daily_ingest.sh       # Cron wrapper (runs daily at 06:00)
├── tests/
│   └── test_ingest.py        # Unit + integration tests
├── .github/workflows/
│   └── daily.yml             # GitHub Actions daily run
├── data/
│   ├── raw/                  # Downloaded CSVs (gitignored)
│   └── processed/            # Parquet/CSV outputs (gitignored)
├── logs/                     # Ingestion logs (gitignored)
├── requirements.txt
└── README.md
```

## ⚙️ Configuration

Edit `config/sources.yaml` to:
- Enable/disable sources
- Select leagues (football-data.co.uk: 27 leagues configured)
- Adjust football-charts MCP rate limits
- Choose soccerdata sources (FBref, Understat, ClubElo, Transfermarkt, WhoScored)

## 🔄 Automated Daily Runs

### Option A: System Cron (Linux/macOS/WSL)
```bash
# Edit crontab
crontab -e

# Add line (runs daily at 06:00)
0 6 * * * /path/to/football-data-pipeline/scripts/daily_ingest.sh
```

### Option B: GitHub Actions (Free, Cloud)
- Push to GitHub → workflow runs daily at 06:00 UTC
- Artifacts uploaded (Parquet + CSV, 30-day retention)
- Enable auto-commit by changing `if: false` → `if: true` in `.github/workflows/daily.yml`

### Option C: Windows Task Scheduler
- Create Basic Task → Daily 06:00
- Action: `C:\path\to\python.exe -m src.ingest ...`
- Start in: `C:\path\to\football-data-pipeline`

## 📈 Output Schema (Normalized)

### `matches` table
| Field | Type | Description |
|-------|------|-------------|
| `match_id` | string | Unique hash (source + teams + date) |
| `source` | string | open-matchday \| football-data.co.uk \| football-charts |
| `league` | string | League name |
| `country` | string | Country |
| `season` | string | e.g., "2627" |
| `date` | date | YYYY-MM-DD |
| `home_team` / `away_team` | string | Team names |
| `home_score` / `away_score` | int | Full-time goals |
| `ht_home_score` / `ht_away_score` | int | Half-time goals |
| `result` | string | H / D / A |
| `xG_home` / `xG_away` | float | Expected goals (via soccerdata) |
| `shots_*` / `shots_on_target_*` | int | Shot stats |
| `corners_*` / `cards_*` | int | Discipline |
| `elo_home_pre` / `elo_away_pre` | float | ClubElo ratings pre-match |
| `market_value_*` | float | Transfermarkt squad values (€M) |
| `odds_home` / `odds_draw` / `odds_away` | float | Closing odds (Pinnacle/Bet365) |
| `goal_times` | string | Comma-separated minute markers |
| `first_goal_time` | int | First goal minute |

### `teams` & `leagues` tables
Defined in `config/sources.yaml` → `output_schema`

## 🧪 Testing

```bash
# Run all tests
pytest tests/ -v

# With coverage
pytest tests/ -v --cov=src --cov-report=term-missing
```

## 📦 Data Access (Python)

```python
import pandas as pd

# Load latest
df = pd.read_parquet("data/processed/matches_latest.parquet")

# Filter examples
arsenal_home = df[(df['home_team'] == 'Arsenal') & (df['season'] == '2627')]
high_xg = df[df['xG_home'] > 2.5]
pl_matches = df[df['league'].str.contains('Premier League')]

# Merge with team elo
team_elo = df[['home_team', 'elo_home_pre']].drop_duplicates()
```

## 🔑 Optional: Higher Rate Limits

For football-charts MCP (25 req/day free → 200/day with key):
1. Get free API key at [football-charts.com/developers](https://www.football-charts.com/developers)
2. Add to GitHub Secrets: `FOOTBALL_CHARTS_API_KEY`
3. Uncomment `env:` section in `.github/workflows/daily.yml`

Academic institutions: email for 12-month full-history access.

## 📜 Licenses

| Source | License |
|--------|---------|
| open-matchday | MIT |
| football-data.co.uk | Free for personal use |
| football-charts | CC BY 4.0 |
| soccerdata | MIT |
| This pipeline | MIT |

## 🤝 Contributing

1. Fork → feature branch → PR
2. Add tests for new sources/features
3. Update `config/sources.yaml` for new leagues
4. Run `pytest tests/ -v` before PR

## 📞 Support

- Issues: GitHub Issues
- Data questions: Check source documentation links above
- Pipeline errors: Check `logs/ingest.log` and `logs/cron.log`