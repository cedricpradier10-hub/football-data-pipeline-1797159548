#!/bin/bash
# Football Data Pipeline - Daily Ingestion Cron Script
# Add to crontab: 0 6 * * * /path/to/football-data-pipeline/scripts/daily_ingest.sh

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"
LOG_DIR="${PROJECT_DIR}/logs"

mkdir -p "${LOG_DIR}"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "${LOG_DIR}/cron.log"
}

log "=== Daily ingestion started ==="

if [[ -f "${VENV_DIR}/bin/activate" ]]; then
    source "${VENV_DIR}/bin/activate"
    log "Virtual environment activated"
else
    log "WARNING: Virtual environment not found at ${VENV_DIR}"
    log "Creating virtual environment..."
    python3 -m venv "${VENV_DIR}"
    source "${VENV_DIR}/bin/activate"
    pip install --upgrade pip
    pip install -r "${PROJECT_DIR}/requirements.txt"
    pip install soccerdata
fi

cd "${PROJECT_DIR}"

log "Running pipeline: open-matchday + football-data.co.uk + football-charts MCP + soccerdata enrichment"
python -m src.ingest \
    --sources open_matchday football_data_co_uk football_charts_mcp \
    --format both \
    2>&1 | tee -a "${LOG_DIR}/cron.log"

if [[ ${PIPESTATUS[0]} -eq 0 ]]; then
    log "✅ Pipeline completed successfully"

    LATEST_PARQUET="${PROJECT_DIR}/data/processed/matches_latest.parquet"
    if [[ -f "${LATEST_PARQUET}" ]]; then
        ROW_COUNT=$(python -c "import pandas as pd; print(len(pd.read_parquet('${LATEST_PARQUET}')))")
        log "📊 Latest dataset: ${ROW_COUNT} matches"
    fi

    find "${PROJECT_DIR}/data/raw" -name "*.csv" -mtime +30 -delete 2>/dev/null
    find "${PROJECT_DIR}/logs" -name "*.log" -mtime +30 -delete 2>/dev/null
    log "🧹 Cleaned old files"
else
    log "❌ Pipeline failed with exit code ${PIPESTATUS[0]}"
    exit 1
fi

log "=== Daily ingestion completed ==="