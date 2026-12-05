import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from market_engine import (
    forecast_history,
    generate_report,
    init_db,
    latest_report,
    now_local,
    price_history_db,
    report_history,
    stored_articles,
)

st.set_page_config(
    page_title="Gold & Bitcoin Intelligence",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)
init_db()

st.title("Gold & Bitcoin Market Intelligence")
st.caption("Daily news, technical indicators and macroeconomic context | USD")

with st.sidebar:
    st.header("Controls")
    st.write(f"Local time: **{now_local().strftime('%d %b %Y, %H:%M %Z')}**")
    if st.button("Refresh market data and generate report", type="primary", use_container_width=True):
        with st.spinner("Collecting market data, news and generating analysis..."):
            try:
                generate_report()
                st.success("Report generated.")
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Report generation failed: {exc}")
    st.divider()
    st.markdown("**Scheduled reports**")
    st.write("07:00 and 18:00 Africa/Johannesburg")
    st.caption("Keep scheduler.py running separately for automatic reports.")

report = latest_report()
if not report:
    st.info("No report has been generated yet. Select **Refresh market data and generate report** in the sidebar.")
    st.stop()

data = report.get("data", {})
prices = data.get("prices", {})
technical = data.get("technical", {})
errors = data.get("errors", {})
freshness = data.get("freshness", {})
market_regimes = data.get("market_regimes", {})
scenarios = data.get("scenarios", {})

st.caption(f"Latest report: {data.get('generated_at', 'Unknown')}")

c1, c2, c3, c4 = st.columns(4)
btc = prices.get("bitcoin", {})
gold = prices.get("gold", {})
with c1:
    st.metric("Bitcoin (BTC/USD)", f"${btc['price']:,.2f}" if btc.get("price") is not None else "Unavailable",
              f"{btc.get('change_24h', 0):+.2f}%" if btc.get("change_24h") is not None else None)
with c2:
    st.metric("Gold (provider quote / futures proxy)", f"${gold['price']:,.2f}" if gold.get("price") is not None else "Unavailable",
              help=f"Source: {gold.get('source', 'N/A')}")
with c3:
    st.metric("BTC 24h volume", f"${btc['volume_24h']:,.0f}" if btc.get("volume_24h") else "Unavailable")
with c4:
    st.metric("BTC market cap", f"${btc['market_cap']:,.0f}" if btc.get("market_cap") else "Unavailable")

if errors:
    with st.expander("Data collection warnings"):
        for key, value in errors.items():
            st.warning(f"{key}: {value}")

tab_overview, tab_technical, tab_news, tab_macro, tab_reports = st.tabs(
    ["Overview & AI report", "Technical analysis", "News intelligence", "Fundamentals", "Report history"]
)

with tab_overview:
    ai = report.get("ai", {})
    st.subheader("AI market intelligence")
    if ai.get("text"):
        st.markdown(ai["text"])
    else:
        st.info(ai.get("summary", "AI report not available. Configure GEMINI_API_KEY in .env."))
        if ai.get("gold_view"):
            st.markdown(f"**Gold:** {ai['gold_view']}")
        if ai.get("bitcoin_view"):
            st.markdown(f"**Bitcoin:** {ai['bitcoin_view']}")
    st.caption("AI output is an interpretation of collected data, not a price forecast or trading signal.")

    st.subheader("Market regime classification")
    regime_cols = st.columns(2)
    for col, asset, label in [(regime_cols[0], "gold", "Gold"), (regime_cols[1], "bitcoin", "Bitcoin")]:
        regime = market_regimes.get(asset, {})
        with col:
            st.markdown(f"**{label}**")
            st.metric("Regime", regime.get("label", "Not available"))
            st.write(f"Volatility: **{regime.get('volatility', 'Unknown')}**")
            if regime.get("atr_pct") is not None:
                st.write(f"ATR as % of price: {regime['atr_pct']:.3f}%")
            if regime.get("reason"):
                st.caption(regime["reason"])
    st.caption("Rule-based classification from trend, RSI momentum, MACD and ATR. High-volatility takes precedence; this is descriptive, not predictive.")

    st.subheader("Data freshness")
    asset_freshness = freshness.get("assets", {})
    freshness_rows = []
    for asset, label in [("bitcoin", "Bitcoin"), ("gold", "Gold")]:
        item = asset_freshness.get(asset, {})
        freshness_rows.append({
            "Asset": label,
            "Source": item.get("source", "Unknown"),
            "Price data": item.get("status", "Not recorded"),
            "Provider timestamp": item.get("provider_timestamp") or "Not supplied",
            "Retrieved at": item.get("retrieved_at") or "Not recorded",
            "Technical history": item.get("technical_history_status", "Not recorded"),
        })
    st.dataframe(pd.DataFrame(freshness_rows), hide_index=True, use_container_width=True)
    st.caption("A recent retrieval time does not prove that the provider's underlying quote is real-time. Provider timestamps and source limitations are shown where available.")

    st.subheader("Conditional market scenarios")
    scenario_cols = st.columns(2)
    for col, asset, label in [(scenario_cols[0], "gold", "Gold"), (scenario_cols[1], "bitcoin", "Bitcoin")]:
        item = scenarios.get(asset, {})
        with col:
            st.markdown(f"**{label}**")
            if item.get("status") != "conditional":
                st.info(item.get("note", "Scenario levels unavailable."))
            else:
                st.markdown(f"**Bullish condition:** {item['bullish']['condition']}")
                st.markdown(f"**Bullish invalidation:** {item['bullish']['invalidation']}")
                st.markdown(f"**Bearish condition:** {item['bearish']['condition']}")
                st.markdown(f"**Bearish invalidation:** {item['bearish']['invalidation']}")
                st.caption(item.get("note", ""))
    st.caption("Scenarios use 20-session high/low levels only. They are conditional technical reference points, not price targets, probabilities or trading instructions.")

    st.subheader("Market snapshot")
    left, right = st.columns(2)
    for col, asset, label in [(left, "gold", "Gold"), (right, "bitcoin", "Bitcoin")]:
        with col:
            st.markdown(f"**{label}**")
            t = technical.get(asset, {})
            st.write(f"Trend: **{t.get('trend', 'Unavailable')}**")
            st.write(f"Momentum: **{t.get('momentum', 'Unavailable')}**")
            st.write(f"MACD: **{t.get('macd_state', 'Unavailable')}**")
            if t.get("rsi14") is not None:
                st.write(f"RSI (14): **{t['rsi14']:.1f}**")

with tab_technical:
    st.subheader("Technical indicators")
    for asset, label in [("gold", "Gold — provider quote / GC=F futures proxy"), ("bitcoin", "Bitcoin — BTC/USD")]:
        t = technical.get(asset, {})
        st.markdown(f"### {label}")
        if not t:
            st.warning("Technical data unavailable.")
            continue
        cols = st.columns(4)
        cols[0].metric("Trend", t.get("trend", "N/A"))
        cols[1].metric("RSI (14)", f"{t['rsi14']:.1f}" if t.get("rsi14") is not None else "N/A")
        cols[2].metric("MACD", t.get("macd_state", "N/A"))
        cols[3].metric("1-day change", f"{t['daily_change_pct']:+.2f}%" if t.get("daily_change_pct") is not None else "N/A")
        st.write({
            "EMA 20": round(t["ema20"], 4) if t.get("ema20") is not None else None,
            "EMA 50": round(t["ema50"], 4) if t.get("ema50") is not None else None,
            "EMA 200": round(t["ema200"], 4) if t.get("ema200") is not None else None,
            "20-day support (lowest low)": round(t["support_20d"], 4) if t.get("support_20d") is not None else None,
            "20-day resistance (highest high)": round(t["resistance_20d"], 4) if t.get("resistance_20d") is not None else None,
            "ATR (14)": round(t["atr14"], 4) if t.get("atr14") is not None else None,
        })
        st.caption("Support/resistance are simple 20-session extrema, not validated chart levels.")

    st.subheader("Stored price observations")
    for asset, label in [("gold", "Gold"), ("bitcoin", "Bitcoin")]:
        rows = price_history_db(asset, 100)
        if rows:
            frame = pd.DataFrame(rows)
            frame["timestamp"] = pd.to_datetime(frame["timestamp"])
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=frame["timestamp"], y=frame["price"], mode="lines+markers", name=label))
            fig.update_layout(height=260, margin=dict(l=10, r=10, t=20, b=10), yaxis_title="USD", xaxis_title="")
            st.plotly_chart(fig, use_container_width=True)

with tab_news:
    st.subheader("Collected news")
    articles = stored_articles(100)
    if not articles:
        st.info("No news has been collected. Add GNEWS_API_KEY and/or FINNHUB_API_KEY to .env.")
    else:
        filter_asset = st.selectbox("Filter news", ["All", "gold", "bitcoin", "macro"])
        for article in articles:
            if filter_asset != "All" and article.get("asset") != filter_asset:
                continue
            with st.container(border=True):
                st.markdown(f"**{article.get('title', 'Untitled')}**")
                st.caption(
                    f"{article.get('source', 'Unknown source')} · "
                    f"{article.get('published_at', 'Publication time unavailable')} · "
                    f"{article.get('asset', 'unclassified')}"
                )
                if article.get("summary"):
                    st.write(article["summary"])
                if article.get("url"):
                    st.markdown(f"[Open original article]({article['url']})")

with tab_macro:
    st.subheader("Macroeconomic indicators")
    macro = data.get("macro", {})
    if macro.get("status") != "ok":
        st.info(macro.get("note", "FRED data unavailable."))
        st.markdown("Get a free FRED API key: https://fred.stlouisfed.org/docs/api/api_key.html")
    else:
        names = {
            "fed_funds_rate": "Federal funds rate (%)",
            "cpi": "CPI index",
            "10y_treasury_yield": "10-year Treasury yield (%)",
            "broad_us_dollar_index": "Broad US Dollar Index (not DXY)",
        }
        for key, label in names.items():
            item = macro.get(key, {})
            if item.get("latest") is not None:
                st.metric(label, f"{item['latest']:,.3f}", help=f"Observation date: {item.get('date', 'unknown')}")
                freshness_item = freshness.get("macro", {}).get(key, {})
                st.caption(f"Data status: {freshness_item.get('status', item.get('freshness', 'Historical observation'))}")
            elif item.get("error"):
                st.warning(f"{label}: {item['error']}")
        st.caption("FRED series are released at different frequencies and may be revised. They are not all intraday market prices.")

with tab_reports:
    st.subheader("Previous reports")
    history = report_history(30)
    if not history:
        st.info("No previous reports yet.")
    for created_at, old_report in history:
        with st.expander(created_at):
            old_ai = old_report.get("ai", {})
            st.markdown(old_ai.get("text") or old_ai.get("summary", "No AI narrative saved."))
            st.download_button(
                "Download report JSON",
                data=json.dumps(old_report, indent=2, default=str),
                file_name=f"market_report_{created_at[:10]}.json",
                mime="application/json",
                key=f"download_{created_at}",
            )

    st.divider()
    st.subheader("Forecast evaluation")
    st.caption("Returns are measured from the report-time reference price to the first stored price observation at or after each horizon. This is not a hit-rate score.")
    evaluations = forecast_history(200)
    if not evaluations:
        st.info("Forecast tracking starts with reports generated after this update.")
    else:
        eval_frame = pd.DataFrame(evaluations)
        display_cols = [
            "asset", "created_at", "reference_price", "regime",
            "return_24h_pct", "evaluated_24h_at",
            "return_7d_pct", "evaluated_7d_at",
            "return_30d_pct", "evaluated_30d_at",
        ]
        st.dataframe(eval_frame[display_cols], hide_index=True, use_container_width=True)
        st.caption("Blank horizon values mean that the horizon has not yet matured or no subsequent stored quote is available. A report cannot be evaluated retrospectively if no matching price observation was stored.")

st.divider()
st.caption("Sources are shown per data item where available. Verify important figures with primary sources before making financial decisions.")
