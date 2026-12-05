import os
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from dotenv import load_dotenv

load_dotenv(override=True)

DB_PATH = os.getenv("DB_PATH", "market_intelligence.db")
TZ_NAME = os.getenv("APP_TIMEZONE", "Africa/Johannesburg")
LOCAL_TZ = ZoneInfo(TZ_NAME)
TIMEOUT = 20


def now_local():
    return datetime.now(LOCAL_TZ)


def db_connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db_connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                payload TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS articles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                source TEXT,
                url TEXT,
                published_at TEXT,
                asset TEXT,
                summary TEXT,
                UNIQUE(url)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                asset TEXT NOT NULL,
                price REAL,
                source TEXT
            )
        """)
        # Forecast snapshots are additive; existing reports/articles/prices are preserved.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS forecast_tracking (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_id INTEGER,
                asset TEXT NOT NULL,
                created_at TEXT NOT NULL,
                reference_price REAL,
                regime TEXT,
                scenarios_json TEXT,
                evaluated_24h_at TEXT,
                actual_24h_price REAL,
                return_24h_pct REAL,
                evaluated_7d_at TEXT,
                actual_7d_price REAL,
                return_7d_pct REAL,
                evaluated_30d_at TEXT,
                actual_30d_price REAL,
                return_30d_pct REAL
            )
        """)
        conn.commit()


def safe_get(url, params=None, headers=None):
    response = requests.get(url, params=params, headers=headers, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def get_bitcoin_price():
    api_key = os.getenv("COINGECKO_API_KEY", "").strip()
    headers = {"x-cg-demo-api-key": api_key} if api_key else {}
    try:
        data = safe_get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": "bitcoin", "vs_currencies": "usd",
                    "include_24hr_change": "true", "include_24hr_vol": "true",
                    "include_market_cap": "true"},
            headers=headers
        )
        item = data["bitcoin"]
        return {
            "price": float(item["usd"]),
            "change_24h": float(item.get("usd_24h_change", 0)),
            "volume_24h": float(item.get("usd_24h_vol", 0)),
            "market_cap": float(item.get("usd_market_cap", 0)),
            "source": "CoinGecko",
            "retrieved_at": now_local().isoformat(),
            "freshness": "recently retrieved; provider quote timestamp not supplied"
        }
    except Exception as exc:
        hist = yf.Ticker("BTC-USD").history(period="5d", interval="1d")
        if hist.empty:
            raise RuntimeError(f"Bitcoin price unavailable (CoinGecko: {exc})")
        price = float(hist["Close"].dropna().iloc[-1])
        change = float(hist["Close"].pct_change().dropna().iloc[-1] * 100) if len(hist) > 1 else 0.0
        observed_at = hist.index[-1].isoformat() if len(hist.index) else None
        return {"price": price, "change_24h": change, "volume_24h": None,
                "market_cap": None, "source": "Yahoo Finance fallback",
                "observed_at": observed_at, "freshness": "daily historical observation"}


def get_gold_price():
    try:
        data = safe_get(
            "https://api.goldprice.dev/v1/prices",
            params={"symbol": "XAU-USD-SPOT"}
        )
        rows = data.get("symbols") or data.get("data") or []
        if isinstance(rows, dict):
            rows = [rows]
        if rows:
            item = rows[0]
            return {"price": float(item.get("price") or item.get("value")),
                    "source": "GoldPrice.dev",
                    "timestamp": item.get("computed_at"),
                    "stale": item.get("is_stale", False)}
    except Exception:
        pass

    # Yahoo Finance futures fallback; this is not the same as spot XAU/USD.
    hist = yf.Ticker("GC=F").history(period="5d", interval="1d")
    if hist.empty:
        raise RuntimeError("Gold price unavailable from GoldPrice.dev and Yahoo Finance.")
    return {"price": float(hist["Close"].dropna().iloc[-1]),
            "source": "Yahoo Finance Gold Futures (GC=F) fallback",
            "timestamp": None, "stale": None}


def get_history(ticker, period="1y", interval="1d"):
    frame = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=True)
    if frame.empty:
        raise RuntimeError(f"No historical data returned for {ticker}")
    frame = frame.reset_index()
    frame.columns = [str(c).lower().replace(" ", "_") for c in frame.columns]
    time_col = "date" if "date" in frame.columns else "datetime"
    if time_col not in frame.columns:
        time_col = frame.columns[0]
    frame = frame.rename(columns={time_col: "date"})
    frame["date"] = pd.to_datetime(frame["date"], utc=True).dt.tz_convert(None)
    return frame


def add_indicators(frame):
    df = frame.copy()
    close = pd.to_numeric(df["close"], errors="coerce")
    df["ema20"] = close.ewm(span=20, adjust=False).mean()
    df["ema50"] = close.ewm(span=50, adjust=False).mean()
    df["ema200"] = close.ewm(span=200, adjust=False).mean()

    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi14"] = 100 - (100 / (1 + rs))

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]

    df["atr14"] = (
        pd.concat([
            (df["high"] - df["low"]).abs(),
            (df["high"] - close.shift()).abs(),
            (df["low"] - close.shift()).abs()
        ], axis=1).max(axis=1).rolling(14).mean()
    )
    df["return_1d"] = close.pct_change() * 100
    return df


def technical_summary(frame):
    df = add_indicators(frame).dropna(subset=["close"])
    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else last
    close = float(last["close"])
    rsi = float(last["rsi14"]) if pd.notna(last["rsi14"]) else None
    ema20 = float(last["ema20"]) if pd.notna(last["ema20"]) else None
    ema50 = float(last["ema50"]) if pd.notna(last["ema50"]) else None
    ema200 = float(last["ema200"]) if pd.notna(last["ema200"]) else None
    macd = float(last["macd"]) if pd.notna(last["macd"]) else None
    macd_signal = float(last["macd_signal"]) if pd.notna(last["macd_signal"]) else None

    if ema20 and ema50 and ema200:
        trend = "Bullish" if close > ema20 > ema50 > ema200 else (
            "Bearish" if close < ema20 < ema50 < ema200 else "Mixed"
        )
    else:
        trend = "Insufficient history"

    momentum = "Neutral"
    if rsi is not None:
        if rsi >= 70:
            momentum = "Overbought"
        elif rsi <= 30:
            momentum = "Oversold"
        elif rsi > 55:
            momentum = "Positive"
        elif rsi < 45:
            momentum = "Negative"

    macd_state = "Positive" if macd is not None and macd_signal is not None and macd > macd_signal else "Negative"
    recent = df.tail(20)
    support = float(recent["low"].min()) if "low" in recent else None
    resistance = float(recent["high"].max()) if "high" in recent else None

    return {
        "last_close": close,
        "daily_change_pct": float(last["return_1d"]) if pd.notna(last["return_1d"]) else None,
        "rsi14": rsi, "ema20": ema20, "ema50": ema50, "ema200": ema200,
        "macd": macd, "macd_signal": macd_signal, "macd_state": macd_state,
        "trend": trend, "momentum": momentum,
        "support_20d": support, "resistance_20d": resistance,
        "atr14": float(last["atr14"]) if pd.notna(last["atr14"]) else None
    }


def get_news():
    articles = []
    gnews_key = os.getenv("GNEWS_API_KEY", "").strip()
    finnhub_key = os.getenv("FINNHUB_API_KEY", "").strip()

    queries = [
        ("gold", "gold OR XAU OR bullion OR precious metals OR Federal Reserve"),
        ("bitcoin", "bitcoin OR BTC OR cryptocurrency OR bitcoin ETF"),
        ("macro", "Federal Reserve OR US inflation OR Treasury yields OR dollar index")
    ]

    if gnews_key:
        for asset, query in queries:
            try:
                data = safe_get(
                    "https://gnews.io/api/v4/search",
                    params={"q": query, "lang": "en", "max": 10, "sortby": "publishedAt",
                            "apikey": gnews_key}
                )
                for item in data.get("articles", []):
                    articles.append({
                        "title": item.get("title", ""),
                        "summary": item.get("description", "") or item.get("content", ""),
                        "url": item.get("url", ""),
                        "source": (item.get("source") or {}).get("name", "GNews"),
                        "published_at": item.get("publishedAt", ""),
                        "asset": asset
                    })
            except Exception:
                continue

    if finnhub_key:
        for category in ["general", "crypto"]:
            try:
                data = safe_get(
                    "https://finnhub.io/api/v1/news",
                    params={"category": category, "token": finnhub_key}
                )
                for item in data[:30]:
                    articles.append({
                        "title": item.get("headline", ""),
                        "summary": item.get("summary", ""),
                        "url": item.get("url", ""),
                        "source": item.get("source", "Finnhub"),
                        "published_at": datetime.fromtimestamp(item.get("datetime", 0), timezone.utc).isoformat(),
                        "asset": "bitcoin" if category == "crypto" else "macro"
                    })
            except Exception:
                continue

    # Remove duplicates and empty titles.
    unique = {}
    for article in articles:
        title = article.get("title", "").strip()
        url = article.get("url", "").strip()
        key = url or title.lower()
        if title and key and key not in unique:
            unique[key] = article
    return list(unique.values())


def get_fred_macro():
    key = os.getenv("FRED_API_KEY", "").strip()
    if not key:
        return {"status": "FRED_API_KEY not configured",
                "note": "Add a free FRED API key to enable macroeconomic series."}

    series = {
        "fed_funds_rate": "FEDFUNDS",
        "cpi": "CPIAUCSL",
        "10y_treasury_yield": "DGS10",
        "broad_us_dollar_index": "DTWEXBGS"
    }
    output = {"status": "ok"}
    for name, series_id in series.items():
        try:
            data = safe_get(
                "https://api.stlouisfed.org/fred/series/observations",
                params={"series_id": series_id, "api_key": key, "file_type": "json",
                        "sort_order": "desc", "limit": 2}
            )
            values = [x for x in data.get("observations", []) if x.get("value") not in (None, ".")]
            output[name] = {
                "latest": float(values[0]["value"]) if values else None,
                "date": values[0]["date"] if values else None,
                "previous": float(values[1]["value"]) if len(values) > 1 else None,
                "freshness": "historical observation; release frequency varies"
            }
        except Exception as exc:
            output[name] = {"error": str(exc)}
    return output


def classify_news(articles):
    positive_gold = ["safe haven", "central bank buying", "rate cut", "geopolitical", "weak dollar", "inflation"]
    negative_gold = ["rate hike", "strong dollar", "higher yields", "hawkish"]
    positive_btc = ["etf inflow", "institutional adoption", "approval", "accumulation", "bullish"]
    negative_btc = ["outflow", "hack", "ban", "lawsuit", "liquidation", "bearish", "regulation crackdown"]

    for article in articles:
        text = (article.get("title", "") + " " + article.get("summary", "")).lower()
        asset = article.get("asset", "macro")
        pos = positive_btc if asset == "bitcoin" else positive_gold
        neg = negative_btc if asset == "bitcoin" else negative_gold
        p = sum(term in text for term in pos)
        n = sum(term in text for term in neg)
        article["keyword_sentiment"] = "Positive" if p > n else ("Negative" if n > p else "Neutral")
    return articles


def gemini_analysis(payload):
    key = os.getenv("GEMINI_API_KEY", "").strip()

    if not key:
        return {
            "status": "AI not configured",
            "summary": "Add GEMINI_API_KEY to your .env file.",
            "gold_view": "Review technical trends and macroeconomic drivers.",
            "bitcoin_view": "Review momentum, liquidity and risk appetite.",
            "caveat": "Market information, not a trading recommendation."
        }

    model = os.getenv(
        "GEMINI_MODEL",
        "gemini-3.5-flash-lite"
    ).strip()
    print(f"DEBUG: Gemini model selected = {model}")

    prompt = f"""
You are a cautious financial market research analyst.
Analyse this structured data for Gold (XAU/USD)
and Bitcoin (BTC/USD).

Use only the supplied data.
Do not invent prices, current events or macro releases.
Separate observed facts from interpretation.
Explain bullish and bearish implications.
Mention stale or missing data.

Return concise Markdown with:
Executive summary, Gold outlook, Bitcoin outlook,
cross-asset drivers, catalysts, key risks and data limitations.

Data:
{json.dumps(payload, default=str)[:26000]}
"""

    try:
        url = (
            "https://generativelanguage.googleapis.com/"
            f"v1beta/models/{model}:generateContent"
        )

        response = requests.post(
            url,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": key
            },
            json={
                "contents": [
                    {"parts": [{"text": prompt}]}
                ],
                "generationConfig": {
                    "temperature": 0.2,
                    "maxOutputTokens": 1800
                }
            },
            timeout=45
        )

        response.raise_for_status()
        result = response.json()

        generated_text = (
            result["candidates"][0]["content"]["parts"][0]["text"]
        )

        return {
            "status": "ok",
            "text": generated_text
        }

    except Exception as exc:
        return {
            "status": "AI request failed",
            "summary": f"Gemini analysis unavailable: {exc}"
        }



def _parse_timestamp(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(LOCAL_TZ)
    except (TypeError, ValueError):
        return None


def freshness_label(timestamp, max_age_hours, unknown_label="Age unknown"):
    dt = _parse_timestamp(timestamp)
    if dt is None:
        return unknown_label
    age_hours = max(0.0, (now_local() - dt).total_seconds() / 3600)
    if age_hours <= max_age_hours:
        return f"Recent (observed {age_hours:.1f}h ago)"
    return f"Delayed / historical (observed {age_hours:.1f}h ago)"


def classify_market_regime(asset, tech):
    """Rule-based descriptive regime; not a predictive signal."""
    if not tech or tech.get("last_close") is None:
        return {"label": "Unclassified", "volatility": "Unknown",
                "reason": "Insufficient technical data"}
    trend = str(tech.get("trend", "Mixed")).lower()
    momentum = str(tech.get("momentum", "Neutral")).lower()
    macd = str(tech.get("macd_state", "Neutral")).lower()
    close, atr = tech.get("last_close"), tech.get("atr14")
    atr_pct = (float(atr) / float(close) * 100) if atr and close else None
    high_vol_threshold = 3.0 if asset == "bitcoin" else 1.2
    volatility = ("High" if atr_pct is not None and atr_pct >= high_vol_threshold
                  else "Normal" if atr_pct is not None else "Unknown")
    if volatility == "High":
        label = "High-volatility"
    elif trend == "bullish" and momentum in ("positive", "overbought") and macd == "positive":
        label = "Bullish"
    elif trend == "bearish" and momentum in ("negative", "oversold") and macd == "negative":
        label = "Bearish"
    else:
        label = "Neutral"
    return {"label": label, "volatility": volatility,
            "atr_pct": round(atr_pct, 3) if atr_pct is not None else None,
            "reason": f"Trend={tech.get('trend')}; momentum={tech.get('momentum')}; MACD={tech.get('macd_state')}"}


def build_scenarios(tech):
    """Technical reference levels only; no invented price targets."""
    support = tech.get("support_20d")
    resistance = tech.get("resistance_20d")
    if support is None or resistance is None:
        return {"status": "unavailable",
                "note": "20-session support/resistance data is required."}
    return {
        "status": "conditional",
        "method": "20-session extrema; levels are indicative, not validated chart levels",
        "bullish": {
            "condition": f"Daily close breaks above {resistance:.4f}",
            "invalidation": f"Daily close falls below {support:.4f}",
            "reference_resistance": resistance
        },
        "bearish": {
            "condition": f"Daily close breaks below {support:.4f}",
            "invalidation": f"Daily close rises above {resistance:.4f}",
            "reference_support": support
        },
        "note": "These are conditional technical scenarios, not probability-weighted forecasts or trading instructions."
    }


def _insert_forecast_snapshots(report_id, payload):
    created_at = payload.get("generated_at") or now_local().isoformat()
    prices = payload.get("prices", {})
    technical = payload.get("technical", {})
    regimes = payload.get("market_regimes", {})
    scenarios = payload.get("scenarios", {})
    with db_connect() as conn:
        for asset in ("gold", "bitcoin"):
            price = prices.get(asset, {}).get("price")
            if price is None:
                continue
            conn.execute("""
                INSERT INTO forecast_tracking
                (report_id, asset, created_at, reference_price, regime, scenarios_json)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (report_id, asset, created_at, float(price),
                  regimes.get(asset, {}).get("label"),
                  json.dumps(scenarios.get(asset, {}), default=str)))
        conn.commit()


def evaluate_due_forecasts():
    """Evaluate each horizon using the first stored quote at/after its due time."""
    now = now_local()
    horizons = [(24, "24h"), (7, "7d"), (30, "30d")]
    with db_connect() as conn:
        rows = conn.execute("SELECT * FROM forecast_tracking").fetchall()
        for row in rows:
            created = _parse_timestamp(row["created_at"])
            reference = row["reference_price"]
            if not created or not reference:
                continue
            for days, suffix in horizons:
                at_col, price_col, return_col = (
                    f"evaluated_{suffix}_at", f"actual_{suffix}_price", f"return_{suffix}_pct")
                if row[at_col] or now < created + timedelta(days=days):
                    continue
                due = (created + timedelta(days=days)).isoformat()
                observation = conn.execute("""
                    SELECT timestamp, price FROM price_history
                    WHERE asset=? AND timestamp>=? AND price IS NOT NULL
                    ORDER BY timestamp ASC LIMIT 1
                """, (row["asset"], due)).fetchone()
                if observation:
                    actual = float(observation["price"])
                    ret = (actual / float(reference) - 1) * 100
                    conn.execute(f"""
                        UPDATE forecast_tracking SET {at_col}=?, {price_col}=?, {return_col}=?
                        WHERE id=?
                    """, (observation["timestamp"], actual, ret, row["id"]))
        conn.commit()


def forecast_history(limit=100):
    init_db()
    with db_connect() as conn:
        rows = conn.execute("""
            SELECT asset, created_at, reference_price, regime, scenarios_json,
                   evaluated_24h_at, actual_24h_price, return_24h_pct,
                   evaluated_7d_at, actual_7d_price, return_7d_pct,
                   evaluated_30d_at, actual_30d_price, return_30d_pct
            FROM forecast_tracking ORDER BY id DESC LIMIT ?
        """, (limit,)).fetchall()
    output = []
    for row in rows:
        item = dict(row)
        try:
            item["scenarios"] = json.loads(item.pop("scenarios_json") or "{}")
        except json.JSONDecodeError:
            item["scenarios"] = {}
        output.append(item)
    return output


def save_price(asset, price, source):
    with db_connect() as conn:
        conn.execute("INSERT INTO price_history(timestamp, asset, price, source) VALUES (?, ?, ?, ?)",
                     (now_local().isoformat(), asset, price, source))
        conn.commit()


def save_articles(articles):
    with db_connect() as conn:
        for item in articles:
            if item.get("url"):
                conn.execute("""
                    INSERT OR IGNORE INTO articles(title, source, url, published_at, asset, summary)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (item.get("title"), item.get("source"), item.get("url"),
                      item.get("published_at"), item.get("asset"), item.get("summary")))
        conn.commit()


def generate_report():
    init_db()
    errors = {}
    prices = {}
    histories = {}
    technical = {}

    for asset, ticker, fetcher in [
        ("bitcoin", "BTC-USD", get_bitcoin_price),
        ("gold", "GC=F", get_gold_price)
    ]:
        try:
            prices[asset] = fetcher()
            save_price(asset, prices[asset]["price"], prices[asset].get("source", "unknown"))
        except Exception as exc:
            errors[f"{asset}_price"] = str(exc)

        try:
            history = get_history(ticker)
            histories[asset] = history
            technical[asset] = technical_summary(history)
        except Exception as exc:
            errors[f"{asset}_history"] = str(exc)

    articles = classify_news(get_news())
    save_articles(articles)
    macro = get_fred_macro()

    generated_at = now_local().isoformat()
    market_regimes = {
        asset: classify_market_regime(asset, technical.get(asset, {}))
        for asset in ("gold", "bitcoin")
    }
    scenarios = {
        asset: build_scenarios(technical.get(asset, {}))
        for asset in ("gold", "bitcoin")
    }
    freshness = {}
    for asset in ("gold", "bitcoin"):
        item = prices.get(asset, {})
        freshness[asset] = {
            "source": item.get("source", "Unavailable"),
            "status": item.get("freshness") or freshness_label(
                item.get("timestamp") or item.get("observed_at"),
                2 if asset == "bitcoin" else 24,
                "Provider timestamp unavailable; freshness unverified"),
            "provider_timestamp": item.get("timestamp") or item.get("observed_at"),
            "retrieved_at": item.get("retrieved_at")
        }
        history_frame = histories.get(asset)
        if history_frame is not None and not history_frame.empty:
            latest_history_time = pd.to_datetime(history_frame["date"].iloc[-1], utc=True)
            freshness[asset]["technical_history_timestamp"] = latest_history_time.isoformat()
            freshness[asset]["technical_history_status"] = freshness_label(
                latest_history_time.isoformat(), 48, "History timestamp unavailable")
    macro_freshness = {}
    for key, item in macro.items():
        if isinstance(item, dict) and item.get("date"):
            macro_freshness[key] = {
                "observation_date": item["date"],
                "status": freshness_label(item["date"] + "T00:00:00+00:00", 24 * 45,
                                          "Observation age unknown")
            }
    payload = {
        "generated_at": generated_at,
        "currency": "USD",
        "prices": prices,
        "technical": technical,
        "macro": macro,
        "news": articles[:40],
        "errors": errors,
        "freshness": {"assets": freshness, "macro": macro_freshness},
        "market_regimes": market_regimes,
        "scenarios": scenarios
    }
    ai = gemini_analysis(payload)
    report = {"data": payload, "ai": ai}
    with db_connect() as conn:
        cursor = conn.execute("INSERT INTO reports(created_at, payload) VALUES (?, ?)",
                              (generated_at, json.dumps(report, default=str)))
        report_id = cursor.lastrowid
        conn.commit()
    _insert_forecast_snapshots(report_id, payload)
    evaluate_due_forecasts()
    return report


def latest_report():
    init_db()
    with db_connect() as conn:
        row = conn.execute("SELECT payload FROM reports ORDER BY id DESC LIMIT 1").fetchone()
    return json.loads(row["payload"]) if row else None


def report_history(limit=20):
    init_db()
    with db_connect() as conn:
        rows = conn.execute("SELECT created_at, payload FROM reports ORDER BY id DESC LIMIT ?",
                            (limit,)).fetchall()
    return [(r["created_at"], json.loads(r["payload"])) for r in rows]


def stored_articles(limit=100):
    init_db()
    with db_connect() as conn:
        rows = conn.execute("SELECT title, source, url, published_at, asset, summary FROM articles ORDER BY id DESC LIMIT ?",
                            (limit,)).fetchall()
    return [dict(r) for r in rows]


def price_history_db(asset, limit=100):
    init_db()
    with db_connect() as conn:
        rows = conn.execute("SELECT timestamp, price FROM price_history WHERE asset=? ORDER BY id DESC LIMIT ?",
                            (asset, limit)).fetchall()
    return list(reversed([dict(r) for r in rows]))
