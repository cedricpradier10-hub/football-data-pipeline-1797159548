#!/usr/bin/env python3
"""
Football Analytics Dashboard - Streamlit + Plotly
Visualize xG, Elo trends, value bets, league tables, goal timing
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from database import DatabaseManager, init_database

st.set_page_config(
    page_title="Football Analytics Dashboard",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    .metric-card { background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%); padding: 1rem; border-radius: 10px; color: white; }
    .value-bet-positive { background-color: #d4edda; border-left: 4px solid #28a745; padding: 0.5rem; margin: 0.25rem 0; }
    .value-bet-negative { background-color: #f8d7da; border-left: 4px solid #dc3545; padding: 0.5rem; margin: 0.25rem 0; }
</style>
""", unsafe_allow_html=True)


@st.cache_resource
def get_db():
    return DatabaseManager()


@st.cache_data(ttl=300)
def load_leagues_seasons():
    db = get_db()
    leagues = db.execute("SELECT DISTINCT league FROM matches ORDER BY league").data['league'].tolist()
    seasons = db.execute("SELECT DISTINCT season FROM matches ORDER BY season DESC").data['season'].tolist()
    return leagues, seasons


@st.cache_data(ttl=300)
def load_league_table(league, season):
    db = get_db()
    return db.get_league_table(league, season).data


@st.cache_data(ttl=300)
def load_xg_analysis(league, season):
    db = get_db()
    return db.get_xg_analysis(league, season).data


@st.cache_data(ttl=300)
def load_value_bets(league, season, min_edge):
    db = get_db()
    return db.get_value_bets(min_edge=min_edge, league=league, season=season).data


@st.cache_data(ttl=300)
def load_elo_trends(team, league, season):
    db = get_db()
    return db.get_elo_trends(team=team, league=league, season=season).data


@st.cache_data(ttl=300)
def load_goal_timing(league, season):
    db = get_db()
    return db.get_goal_timing_stats(league, season).data


@st.cache_data(ttl=300)
def load_team_matches(team, season, limit=50):
    db = get_db()
    return db.get_team_matches(team, season, limit).data


@st.cache_data(ttl=300)
def load_h2h(team1, team2, limit=20):
    db = get_db()
    return db.get_h2h(team1, team2, limit).data


@st.cache_data(ttl=300)
def load_overview_stats(league, season):
    db = get_db()
    sql = """
        SELECT COUNT(*) as total_matches,
               COUNT(CASE WHEN home_score IS NOT NULL THEN 1 END) as played,
               AVG(home_score + away_score) as avg_goals,
               AVG(xG_home + xG_away) as avg_xg,
               COUNT(DISTINCT home_team) as teams
        FROM matches WHERE league = ? AND season = ?
    """
    return db.execute(sql, (league, season)).data.iloc[0].to_dict()


def format_league_name(league: str) -> str:
    return league.replace('_', ' ').replace('-', ' ').title()


def main():
    st.title("⚽ Football Analytics Dashboard")
    st.caption("xG • Elo • Value Bets • League Tables • Goal Timing")

    with st.sidebar:
        st.header("🎛️ Controls")

        leagues, seasons = load_leagues_seasons()

        league = st.selectbox(
            "League",
            options=leagues,
            format_func=format_league_name,
            index=leagues.index("ENG_1_premier-league") if "ENG_1_premier-league" in leagues else 0
        )

        season = st.selectbox("Season", options=seasons, index=0)

        min_edge = st.slider("Min Edge for Value Bets", 0.01, 0.20, 0.05, 0.01)

        st.divider()

        db = get_db()
        st.caption(f"Engine: {db.engine.upper()}")

        if st.button("🔄 Refresh Data"):
            st.cache_data.clear()
            st.rerun()

        if st.button("🗄️ Rebuild Database"):
            with st.spinner("Rebuilding..."):
                init_database()
            st.cache_data.clear()
            st.success("Done!")
            st.rerun()

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "📊 Overview", "🏆 League Table", "📈 xG Analysis",
        "💰 Value Bets", "📉 Elo Trends", "⚡ Goal Timing"
    ])

    with tab1:
        st.subheader(f"{format_league_name(league)} {season} Overview")

        stats = load_overview_stats(league, season)

        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric("Total Matches", stats['total_matches'])
        col2.metric("Played", stats['played'])
        col3.metric("Avg Goals", f"{stats['avg_goals']:.2f}" if stats['avg_goals'] else "N/A")
        col4.metric("Avg xG", f"{stats['avg_xg']:.2f}" if stats['avg_xg'] else "N/A")
        col5.metric("Teams", stats['teams'])

        st.subheader("Recent Matches")
        db = get_db()
        recent = db.execute("""
            SELECT date, home_team, away_team, home_score, away_score, result, xG_home, xG_away
            FROM matches WHERE league = ? AND season = ?
            ORDER BY date DESC LIMIT 20
        """, (league, season)).data

        if len(recent) > 0:
            recent_display = recent.copy()
            recent_display['Score'] = recent_display.apply(
                lambda r: f"{int(r['home_score'])}-{int(r['away_score'])}" if pd.notna(r['home_score']) else "vs", axis=1
            )
            recent_display['xG'] = recent_display.apply(
                lambda r: f"{r['xG_home']:.2f}-{r['xG_away']:.2f}" if pd.notna(r['xG_home']) else "N/A", axis=1
            )
            st.dataframe(
                recent_display[['date', 'home_team', 'away_team', 'Score', 'xG', 'result']]
                .rename(columns={'date': 'Date', 'home_team': 'Home', 'away_team': 'Away', 'result': 'Result'}),
                use_container_width=True, hide_index=True
            )
        else:
            st.info("No match data for this league/season")

    with tab2:
        st.subheader(f"League Table: {format_league_name(league)} {season}")

        table = load_league_table(league, season)

        if len(table) > 0:
            table = table.reset_index(drop=True)
            table.index = table.index + 1
            table.index.name = "Pos"

            def highlight_top(row):
                if row.name <= 4: return ['background-color: #c8e6c9'] * len(row)
                elif row.name <= 6: return ['background-color: #fff9c4'] * len(row)
                elif row.name > len(table) - 3: return ['background-color: #ffcdd2'] * len(row)
                return [''] * len(row)

            styled = table.style.apply(highlight_top, axis=1).format({
                'played': '{:.0f}', 'wins': '{:.0f}', 'draws': '{:.0f}',
                'losses': '{:.0f}', 'gf': '{:.0f}', 'ga': '{:.0f}',
                'gd': '{:+.0f}', 'points': '{:.0f}'
            })
            st.dataframe(styled, use_container_width=True, height=600)
        else:
            st.warning("No played matches yet for this league/season")

    with tab3:
        st.subheader("Expected Goals (xG) Analysis")

        xg_data = load_xg_analysis(league, season)

        if len(xg_data) > 0:
            col1, col2 = st.columns(2)

            with col1:
                st.markdown("**xG Over/Underperformance**")
                fig = px.bar(
                    xg_data.sort_values('xg_overperformance', ascending=True).tail(15),
                    x='xg_overperformance', y='team', orientation='h',
                    color='xg_overperformance', color_continuous_scale='RdYlGn',
                    title="Goals - xG (positive = overperforming)",
                    labels={'xg_overperformance': 'Overperformance', 'team': 'Team'}
                )
                fig.update_layout(height=500, yaxis={'categoryorder': 'total ascending'})
                st.plotly_chart(fig, use_container_width=True)

            with col2:
                st.markdown("**xGA Over/Underperformance**")
                fig = px.bar(
                    xg_data.sort_values('xga_overperformance', ascending=False).tail(15),
                    x='xga_overperformance', y='team', orientation='h',
                    color='xga_overperformance', color_continuous_scale='RdYlGn_r',
                    title="Goals Against - xGA (negative = better defense)",
                    labels={'xga_overperformance': 'Overperformance', 'team': 'Team'}
                )
                fig.update_layout(height=500, yaxis={'categoryorder': 'total ascending'})
                st.plotly_chart(fig, use_container_width=True)

            st.markdown("**xG vs Actual Goals**")
            fig = px.scatter(
                xg_data, x='xg_per_match', y='goals_per_match',
                text='team', size='matches',
                color='xg_overperformance', color_continuous_scale='RdYlGn',
                labels={'xg_per_match': 'xG per Match', 'goals_per_match': 'Goals per Match'},
                title="Teams above diagonal = overperforming xG"
            )
            max_val = max(xg_data['xg_per_match'].max(), xg_data['goals_per_match'].max())
            fig.add_shape(type='line', x0=0, y0=0, x1=max_val, y1=max_val,
                          line=dict(dash='dash', color='gray'))
            fig.update_traces(textposition='top center')
            fig.update_layout(height=500)
            st.plotly_chart(fig, use_container_width=True)

            st.dataframe(
                xg_data.style.format({
                    'matches': '{:.0f}', 'xg_per_match': '{:.2f}',
                    'goals_per_match': '{:.2f}', 'xga_per_match': '{:.2f}',
                    'ga_per_match': '{:.2f}', 'xg_overperformance': '{:+.2f}',
                    'xga_overperformance': '{:+.2f}'
                }),
                use_container_width=True, hide_index=True
            )
        else:
            st.info("No xG data available for this league/season")

    with tab4:
        st.subheader("💰 Value Bet Detection")
        st.caption("Comparing Poisson model probabilities (from xG) vs bookmaker implied probabilities")

        vb_data = load_value_bets(league, season, min_edge)

        if len(vb_data) > 0:
            col1, col2, col3 = st.columns(3)
            col1.metric("Total Value Bets", len(vb_data))
            col2.metric("Avg Edge", f"{vb_data['edge'].mean():.1%}")
            col3.metric("Best Edge", f"{vb_data['edge'].max():.1%}")

            outcome_counts = vb_data['outcome'].value_counts()
            fig = px.pie(values=outcome_counts.values, names=outcome_counts.index.map({'H': 'Home', 'D': 'Draw', 'A': 'Away'}),
                         title="Value Bets by Outcome", color=outcome_counts.index,
                         color_discrete_map={'H': '#28a745', 'D': '#ffc107', 'A': '#dc3545'})
            st.plotly_chart(fig, use_container_width=True)

            display_cols = ['date', 'match', 'outcome', 'model_prob', 'implied_prob', 'edge', 'fair_odds', 'book_odds']
            df_display = vb_data[display_cols].copy()
            df_display['outcome'] = df_display['outcome'].map({'H': '🏠 Home', 'D': '⚖️ Draw', 'A': '🚌 Away'})
            df_display['edge'] = df_display['edge'].apply(lambda x: f"{x:.1%}")
            df_display['model_prob'] = df_display['model_prob'].apply(lambda x: f"{x:.1%}")
            df_display['implied_prob'] = df_display['implied_prob'].apply(lambda x: f"{x:.1%}")

            st.dataframe(
                df_display.rename(columns={
                    'date': 'Date', 'match': 'Match', 'outcome': 'Bet',
                    'model_prob': 'Model %', 'implied_prob': 'Implied %',
                    'edge': 'Edge', 'fair_odds': 'Fair Odds', 'book_odds': 'Book Odds'
                }),
                use_container_width=True, hide_index=True
            )
        else:
            st.info(f"No value bets found with edge ≥ {min_edge:.0%}")

    with tab5:
        st.subheader("📉 Elo Rating Trends")

        db = get_db()
        teams = db.execute("""
            SELECT DISTINCT home_team as team FROM matches WHERE league = ? AND season = ?
            UNION SELECT DISTINCT away_team FROM matches WHERE league = ? AND season = ?
            ORDER BY team
        """, (league, season, league, season)).data['team'].tolist()

        col1, col2 = st.columns([1, 3])
        with col1:
            selected_team = st.selectbox("Select Team", options=teams, index=0)

        if selected_team:
            elo_data = load_elo_trends(selected_team, league, season)

            if len(elo_data) > 0:
                fig = go.Figure()
                home_data = elo_data[elo_data['venue'] == 'home']
                away_data = elo_data[elo_data['venue'] == 'away']

                fig.add_trace(go.Scatter(
                    x=home_data['date'], y=home_data['elo'],
                    mode='lines+markers', name='Home', line=dict(color='#1f77b4')
                ))
                fig.add_trace(go.Scatter(
                    x=away_data['date'], y=away_data['elo'],
                    mode='lines+markers', name='Away', line=dict(color='#ff7f0e')
                ))

                fig.update_layout(
                    title=f"Elo Rating: {selected_team}",
                    xaxis_title="Date", yaxis_title="Elo Rating",
                    height=400, hovermode='x unified'
                )
                st.plotly_chart(fig, use_container_width=True)

                col1, col2, col3 = st.columns(3)
                col1.metric("Current Elo", f"{elo_data['elo'].iloc[-1]:.0f}")
                col2.metric("Season High", f"{elo_data['elo'].max():.0f}")
                col3.metric("Season Low", f"{elo_data['elo'].min():.0f}")
            else:
                st.info("No Elo data for this team")

    with tab6:
        st.subheader("⚡ Goal Timing Analysis")

        timing_data = load_goal_timing(league, season)

        if len(timing_data) > 0:
            col1, col2 = st.columns(2)

            with col1:
                fig = px.bar(
                    timing_data, x='minute_bucket', y='goals',
                    text='pct', color='pct', color_continuous_scale='Blues',
                    title="Goals by Minute Interval",
                    labels={'minute_bucket': 'Minute Interval', 'goals': 'Goals', 'pct': '%'}
                )
                fig.update_traces(texttemplate='%{text:.1f}%', textposition='outside')
                fig.update_layout(height=400, showlegend=False)
                st.plotly_chart(fig, use_container_width=True)

            with col2:
                fig = px.pie(
                    timing_data, values='goals', names='minute_bucket',
                    title="Goal Distribution by Period",
                    color_discrete_sequence=px.colors.sequential.Blues_r
                )
                fig.update_layout(height=400)
                st.plotly_chart(fig, use_container_width=True)

            st.dataframe(timing_data, use_container_width=True, hide_index=True)
        else:
            st.info("No goal timing data for this league/season")


if __name__ == "__main__":
    main()