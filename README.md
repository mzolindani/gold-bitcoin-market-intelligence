# Gold & Bitcoin Market Intelligence Dashboard

A Python + Streamlit dashboard for Gold (XAU/USD) and Bitcoin (BTC/USD), with twice-daily scheduled reports.



## Dashboard Demonstration

Watch the Gold & Bitcoin Market Intelligence Platform in action.

[![Watch Dashboard Demonstration](https://youtu.be/9r6BytUkhzo)]


## Features

- BTC spot price and 24-hour market statistics from CoinGecko, with Yahoo Finance fallback.
- Gold spot price from GoldPrice.dev, with Yahoo Finance gold-futures fallback.
- Historical daily candles from Yahoo Finance for technical indicators.
- RSI(14), MACD, EMA(20/50/200), ATR(14), 20-session support/resistance.
- Financial news from GNews and Finnhub.
- Macroeconomic series from FRED when a FRED API key is configured.
- Optional Gemini-generated narrative analysis.
- SQLite storage for reports, news and scheduled price observations.
- Streamlit web dashboard.
- APScheduler job at 07:00 and 18:00 Africa/Johannesburg time.

## Important data limitations

- GNews Free is delayed by 12 hours, allows 100 requests/day and is for development/testing and non-commercial use. Do not publish a production/commercial dashboard using the free plan without checking the provider's current terms.
- CoinGecko Demo has a monthly call cap and attribution requirements. Check the current terms and rate limits.
- GoldPrice.dev's keyless spot endpoint is delayed and rate-limited. Each price response includes a timestamp; inspect it before relying on the quote.
- Yahoo Finance via `yfinance` is an unofficial convenience source. It is not an exchange feed and may change or restrict access.
- FRED data is macroeconomic data, not a real-time trading feed. Series are published at different frequencies and can be revised.
- News keyword sentiment is a simple heuristic, not a trained financial sentiment model.
- Technical indicators are calculated from daily candles. The gold fallback uses GC=F futures, not spot XAU/USD.
- This project is for research and education, not financial advice or automated trading.

## 1. Requirements

- Python 3.11 recommended
- Internet connection
- API keys for the optional providers

## 2. Create API keys

Create accounts and keys where needed:

- CoinGecko Demo: https://www.coingecko.com/en/api
- GNews: https://gnews.io/
- Finnhub: https://finnhub.io/
- Gemini API: https://aistudio.google.com/apikey
- FRED: https://fred.stlouisfed.org/docs/api/api_key.html

GoldPrice.dev has a keyless endpoint for the initial XAU/USD spot request:
https://goldprice.dev/docs

GNews free tier is delayed and non-commercial. If this dashboard is for personal use, it can be used for testing; for a public/commercial deployment, use a provider plan whose terms allow that use or replace GNews with an appropriately licensed feed.

## 3. Install

Windows PowerShell:

```powershell
cd gold_bitcoin_intelligence
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
```

Linux/macOS:

```bash
cd gold_bitcoin_intelligence
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and add your API keys. Never commit `.env` to GitHub.

## 4. Run the dashboard

```bash
streamlit run app.py
```

Open the local URL Streamlit prints, normally http://localhost:8501.

Click **Refresh market data and generate report** in the sidebar to collect data immediately.

## 5. Enable automatic reports twice daily

Open a second terminal in the project directory, activate the same virtual environment, then run:

```bash
python scheduler.py
```

Keep this process running. It generates reports at 07:00 and 18:00 in `Africa/Johannesburg` time. The dashboard reads the latest saved report from SQLite.

For a reliable always-on setup, run the scheduler on a machine or server that remains online. A sleeping laptop will miss scheduled runs. The dashboard itself can be started separately.

## 6. Suggested first-run order

1. Start the dashboard and test the no-key fallback for BTC and gold.
2. Add CoinGecko Demo key to improve BTC API reliability.
3. Add GNews and/or Finnhub keys for news collection.
4. Add FRED key for macroeconomic series.
5. Add Gemini key to enable the AI narrative.
6. Start `scheduler.py` in a second terminal.
7. Check the report history after the next scheduled run.

## 7. Troubleshooting

- **No BTC quote:** verify CoinGecko key or try again later; Yahoo Finance fallback may also be unavailable.
- **No gold quote:** verify GoldPrice.dev status; Yahoo `GC=F` fallback is futures, not spot.
- **No news:** check GNews/Finnhub keys and free-tier limits. GNews Free results are delayed by 12 hours.
- **No AI summary:** check `GEMINI_API_KEY` and `GEMINI_MODEL` against the models available in your Google AI Studio account.
- **No FRED values:** check the FRED key and API quota.
- **No scheduled report:** ensure `scheduler.py` is running and the computer is awake at the scheduled times.
- **Timezone:** set `APP_TIMEZONE=Africa/Johannesburg` in `.env`.

## Project structure

```text
gold_bitcoin_intelligence/
├── app.py
├── market_engine.py
├── scheduler.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```
