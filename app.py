import os
from datetime import datetime, timedelta, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from alpaca.data.historical import StockHistoricalDataClient, CryptoHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.data.enums import DataFeed

# Read-only monitor. This app contains no order-submission or money-transfer code.
CAPITAL_BUDGET = 100.00
STOCK_PRICE_LIMIT = 75.00
CRYPTO_PRICE_LIMIT = 75.00
MAX_STOCKS = 7

# Candidate pool: the app filters by latest returned daily close, then selects
# up to seven eligible stocks with the strongest average daily dollar volume.
# This is a curated pool, not a scan of every listed US stock.
STOCK_UNIVERSE = [
    "SOFI", "F", "BAC", "PFE", "T", "INTC", "CSCO", "HPQ",
    "KO", "KHC", "NU", "SNAP", "C", "VALE", "WBD", "USB",
    "KEY", "VZ", "JBLU", "AAL",
]
CRYPTO_UNIVERSE = [
    "XRP/USD", "BTC/USD", "ADA/USD", "DOGE/USD",
    "XLM/USD", "LINK/USD", "LTC/USD",
]

# Human-readable labels shown alongside ticker symbols.
ASSET_INFO = {
    "SOFI": ("SoFi Technologies, Inc.", "Digital financial services company offering banking, lending, and investing products."),
    "F": ("Ford Motor Company", "Automaker producing cars, trucks, commercial vehicles, and related services."),
    "BAC": ("Bank of America Corporation", "Large US bank providing consumer banking, lending, wealth management, and business financial services."),
    "PFE": ("Pfizer Inc.", "Global pharmaceutical company that develops and sells prescription medicines and vaccines."),
    "T": ("AT&T Inc.", "Telecommunications company providing wireless, broadband, and connectivity services."),
    "INTC": ("Intel Corporation", "Semiconductor company designing and manufacturing processors and other computing chips."),
    "CSCO": ("Cisco Systems, Inc.", "Technology company providing networking, cybersecurity, collaboration, and IT infrastructure products."),
    "HPQ": ("HP Inc.", "Technology company known for personal computers, printers, and related services."),
    "KO": ("The Coca-Cola Company", "Beverage company that sells soft drinks, water, sports drinks, and other beverages."),
    "KHC": ("The Kraft Heinz Company", "Packaged food and beverage company with brands across meals, condiments, and snacks."),
    "NU": ("Nu Holdings Ltd.", "Digital financial services company operating the Nubank platform, including banking and credit products."),
    "SNAP": ("Snap Inc.", "Technology and social media company best known for Snapchat and its augmented-reality products."),
    "C": ("Citigroup Inc.", "Global financial services company providing banking, credit cards, and institutional services."),
    "VALE": ("Vale S.A.", "Global mining company focused on iron ore, nickel, and other materials."),
    "WBD": ("Warner Bros. Discovery, Inc.", "Media and entertainment company operating film, television, streaming, and news businesses."),
    "USB": ("U.S. Bancorp", "US financial services company offering consumer and commercial banking, payments, and wealth services."),
    "KEY": ("KeyCorp", "Bank holding company operating KeyBank and providing consumer and commercial financial services."),
    "VZ": ("Verizon Communications Inc.", "Telecommunications company providing wireless, broadband, and network services."),
    "JBLU": ("JetBlue Airways Corporation", "US airline providing passenger air travel and related services."),
    "AAL": ("American Airlines Group Inc.", "Airline holding company operating American Airlines and regional air services."),
    "XRP/USD": ("XRP", "Digital asset associated with the XRP Ledger, a network designed for fast value transfers."),
    "BTC/USD": ("Bitcoin", "Decentralized digital currency that operates on a peer-to-peer blockchain network."),
    "ADA/USD": ("Cardano (ADA)", "Digital asset powering Cardano, a proof-of-stake blockchain platform."),
    "DOGE/USD": ("Dogecoin", "Cryptocurrency that began as a meme-inspired digital currency and is used for peer-to-peer transfers."),
    "XLM/USD": ("Stellar (XLM)", "Digital asset used on the Stellar network, which focuses on moving and exchanging value."),
    "LINK/USD": ("Chainlink (LINK)", "Digital asset used in the Chainlink ecosystem, which connects blockchain applications with external data and services."),
    "LTC/USD": ("Litecoin", "Peer-to-peer cryptocurrency designed for payments, based on technology related to Bitcoin."),
}

st.set_page_config(page_title="Investment Monitor", page_icon="📈", layout="wide")

st.markdown("""
<style>
.block-container {max-width: 1450px; padding-top: 1.6rem; padding-bottom: 3rem;}
[data-testid="stMetric"] {
    background: #252b36;
    border: 1px solid #414b5b;
    padding: 12px 14px;
    border-radius: 13px;
}
[data-testid="stMetricLabel"] {color: #cbd5e1 !important;}
[data-testid="stMetricValue"] {color: #ffffff !important;}
[data-testid="stMetricDelta"] {color: #cbd5e1 !important;}
[data-testid="stMetric"] [data-testid="stMetricValue"] > div {color: #ffffff !important;}
h1, h2, h3 {letter-spacing: -0.025em;}
.small-note {color: #94a3b8; font-size: .88rem;}
</style>
""", unsafe_allow_html=True)

st.title("Investment Monitor")
st.caption("Read-only stock and cryptocurrency scanner · You make every trading decision")

# Read credentials without exposing them in the interface or logs.
try:
    key = st.secrets["APCA_API_KEY_ID"]
    secret = st.secrets["APCA_API_SECRET_KEY"]
except Exception:
    key = os.getenv("APCA_API_KEY_ID", "")
    secret = os.getenv("APCA_API_SECRET_KEY", "")

with st.sidebar:
    st.header("Scanner settings")
    st.metric("Planning capital", "$100.00")
    st.caption("Planning amount only; this is not your Alpaca account balance.")
    st.metric("Maximum stock price", "$75.00")
    st.metric("Maximum crypto price", "$75.00")
    st.metric("Stock slots", "Up to 7")
    st.divider()
    st.caption("Stocks are selected from a curated candidate pool. Only assets with sufficient data and a latest daily close strictly below the limit are eligible.")
    refresh = st.button("Refresh market data", use_container_width=True)

if not key or not secret:
    st.warning("Alpaca credentials are not configured. Add APCA_API_KEY_ID and APCA_API_SECRET_KEY in Streamlit app Settings → Secrets.")
    st.info("Use paper-account credentials. Never put API keys in this public GitHub repository.")
    st.stop()

stock_client = StockHistoricalDataClient(key, secret)
crypto_client = CryptoHistoricalDataClient(key, secret)

@st.cache_data(ttl=300, show_spinner=False)
def fetch_stock_history(symbol, _client):
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=150)
    request = StockBarsRequest(
        symbol_or_symbols=symbol,
        timeframe=TimeFrame.Day,
        start=start,
        end=end,
        limit=120,
        feed=DataFeed.IEX,
    )
    frame = _client.get_stock_bars(request).df
    if frame.empty:
        return pd.DataFrame()
    if isinstance(frame.index, pd.MultiIndex):
        try:
            frame = frame.xs(symbol, level="symbol")
        except KeyError:
            return pd.DataFrame()
    return frame.sort_index()

@st.cache_data(ttl=300, show_spinner=False)
def fetch_crypto_history(symbol, _client):
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=150)
    request = CryptoBarsRequest(
        symbol_or_symbols=symbol,
        timeframe=TimeFrame.Day,
        start=start,
        end=end,
        limit=120,
    )
    frame = _client.get_crypto_bars(request).df
    if frame.empty:
        return pd.DataFrame()
    if isinstance(frame.index, pd.MultiIndex):
        try:
            frame = frame.xs(symbol, level="symbol")
        except KeyError:
            return pd.DataFrame()
    return frame.sort_index()

if refresh:
    st.cache_data.clear()

def calculate_indicators(frame):
    if frame.empty or "close" not in frame.columns or len(frame) < 55:
        return None

    d = frame.copy()
    close = d["close"].astype(float)
    high = d["high"].astype(float) if "high" in d else close
    low = d["low"].astype(float) if "low" in d else close
    volume = d["volume"].astype(float) if "volume" in d else pd.Series(index=d.index, dtype=float)

    d["SMA20"] = close.rolling(20).mean()
    d["SMA50"] = close.rolling(50).mean()
    d["SMA50_PREV5"] = d["SMA50"].shift(5)

    delta = close.diff()
    avg_gain = delta.clip(lower=0).ewm(alpha=1/14, min_periods=14, adjust=False).mean()
    avg_loss = (-delta.clip(upper=0)).ewm(alpha=1/14, min_periods=14, adjust=False).mean()
    rs = avg_gain.div(avg_loss.where(avg_loss != 0))
    d["RSI14"] = 100 - (100 / (1 + rs))

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    d["MACD"] = ema12 - ema26
    d["MACD_SIGNAL"] = d["MACD"].ewm(span=9, adjust=False).mean()

    true_range = pd.concat(
        [(high - low), (high - close.shift()).abs(), (low - close.shift()).abs()],
        axis=1
    ).max(axis=1)
    d["ATR14"] = true_range.rolling(14).mean()

    d["DOLLAR_VOLUME"] = close * volume
    d["AVG_DOLLAR_VOLUME20"] = d["DOLLAR_VOLUME"].rolling(20).mean()
    d["AVG_VOLUME20"] = volume.rolling(20).mean()

    last = d.iloc[-1]
    price = float(last["close"])
    sma20 = float(last["SMA20"])
    sma50 = float(last["SMA50"])
    rsi = float(last["RSI14"]) if pd.notna(last["RSI14"]) else 50.0
    macd = float(last["MACD"])
    macd_signal = float(last["MACD_SIGNAL"])
    sma50_prev = float(last["SMA50_PREV5"]) if pd.notna(last["SMA50_PREV5"]) else sma50
    atr = float(last["ATR14"]) if pd.notna(last["ATR14"]) else 0.0
    atr_pct = (atr / price * 100) if price else 0.0

    ret7 = (price / float(close.iloc[-8]) - 1) * 100
    ret30 = (price / float(close.iloc[-31]) - 1) * 100
    avg_dollar_volume = float(last["AVG_DOLLAR_VOLUME20"]) if pd.notna(last["AVG_DOLLAR_VOLUME20"]) else 0.0
    avg_volume = float(last["AVG_VOLUME20"]) if pd.notna(last["AVG_VOLUME20"]) else 0.0
    latest_volume = float(last["volume"]) if "volume" in last.index and pd.notna(last["volume"]) else 0.0
    volume_ratio = latest_volume / avg_volume if avg_volume > 0 else 0.0

    # Transparent 100-point screening score; not a probability of profit.
    score = 0
    score += 10 if price > sma20 else 0
    score += 10 if sma20 > sma50 else 0
    score += 10 if sma50 > sma50_prev else 0
    score += 10 if 50 <= rsi <= 68 else (5 if 45 <= rsi < 50 else 0)
    score += 10 if macd > macd_signal else 0
    score += 5 if ret7 > 0 else 0
    score += 10 if volume_ratio >= 0.8 else (5 if volume_ratio >= 0.5 else 0)
    score += 10 if 0 < atr_pct <= 5 else (5 if 5 < atr_pct <= 8 else 0)
    distance_sma20 = abs(price / sma20 - 1) * 100 if sma20 else 999
    score += 15 if price > sma20 and distance_sma20 <= 3 else (8 if price > sma20 and distance_sma20 <= 6 else 0)

    score = int(round(score / 90 * 100))

    # Hard warnings override score.
    bearish = price < sma50 and macd < macd_signal and rsi < 45
    overheated = rsi >= 78
    extended = price > sma20 and distance_sma20 > 8

    if bearish or (score <= 30 and price < sma50):
        signal = "SELL"
        explanation = "The trend and momentum have weakened together. If you already own it, review your exit plan; this is not an automatic sell order."
    elif (
        score >= 75 and price > sma20 > sma50 and 48 <= rsi <= 68
        and macd > macd_signal and ret7 > 0 and volume_ratio >= 0.8
        and not extended
    ):
        signal = "BUY"
        explanation = "Several trend and momentum checks agree. Review the entry range and downside risk before deciding; this is not an instruction to buy."
    else:
        signal = "WAIT"
        if overheated or extended:
            explanation = "Price or momentum looks stretched. Avoid chasing; wait for a calmer entry or stronger confirmation."
        else:
            explanation = "The evidence is mixed or not strong enough. Wait for trend, momentum, and volume to align."

    risk = "High" if atr_pct > 8 or rsi >= 78 else ("Moderate" if atr_pct > 4.5 else "Lower")
    return {
        "data": d, "price": price, "sma20": sma20, "sma50": sma50,
        "rsi": rsi, "macd": macd, "macd_signal": macd_signal,
        "ret7": ret7, "ret30": ret30, "score": int(score),
        "signal": signal, "explanation": explanation, "risk": risk,
        "atr_pct": atr_pct, "volume_ratio": volume_ratio,
        "avg_dollar_volume": avg_dollar_volume,
        "distance_sma20": distance_sma20,
    }

@st.fragment(run_every="15m")
def render_dashboard():
    stock_results = {}
    crypto_results = {}
    stock_errors = {}
    crypto_errors = {}

    with st.spinner("Scanning eligible stocks and cryptocurrencies…"):
        for symbol in STOCK_UNIVERSE:
            try:
                frame = fetch_stock_history(symbol, stock_client)
                result = calculate_indicators(frame)
                if result and result["price"] < STOCK_PRICE_LIMIT:
                    stock_results[symbol] = result
            except Exception as exc:
                stock_errors[symbol] = str(exc)

        for symbol in CRYPTO_UNIVERSE:
            try:
                frame = fetch_crypto_history(symbol, crypto_client)
                result = calculate_indicators(frame)
                if result and result["price"] < CRYPTO_PRICE_LIMIT:
                    crypto_results[symbol] = result
            except Exception as exc:
                crypto_errors[symbol] = str(exc)

    # Select up to seven qualifying stocks by average daily dollar volume.
    selected_stocks = sorted(
        stock_results.items(),
        key=lambda item: item[1]["avg_dollar_volume"],
        reverse=True
    )[:MAX_STOCKS]

    # Crypto list contains every supported candidate passing price/history filters.
    all_results = {}
    for symbol, result in selected_stocks:
        all_results[symbol] = ("Stock", result)
    for symbol, result in crypto_results.items():
        all_results[symbol] = ("Crypto", result)

    now = datetime.now(timezone.utc)
    buy_count = sum(1 for _, r in all_results.values() if r["signal"] == "BUY")
    sell_count = sum(1 for _, r in all_results.values() if r["signal"] == "SELL")
    wait_count = sum(1 for _, r in all_results.values() if r["signal"] == "WAIT")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Eligible stocks", f"{len(selected_stocks)} / 7")
    m2.metric("Eligible crypto", str(len(crypto_results)))
    m3.metric("BUY / SELL / WAIT", f"{buy_count} / {sell_count} / {wait_count}")
    m4.metric("Last dashboard check (UTC)", now.strftime("%b %d, %Y · %I:%M %p UTC"))

    st.caption(
        "The timestamp is the dashboard check time in UTC, not the time of the latest market trade. "
        "Prices shown are the latest available daily closes, not live or continuously updating quotes. "
        "Automatic checks run about every 15 minutes; "
        "the manual Refresh market data button is also available."
    )

    st.subheader("Best eligible opportunities")
    if all_results:
        rows = []
        for symbol, (kind, r) in all_results.items():
            asset_name, asset_description = ASSET_INFO.get(symbol, (symbol, "Description not yet available."))
            rows.append({
                "Ticker": symbol,
                "Investment name": asset_name,
                "Description": asset_description,
                "Type": kind,
                "Latest close": r["price"],
                "Signal": r["signal"],
                "Score / 100": r["score"],
                "7-day change": r["ret7"],
                "30-day change": r["ret30"],
                "Risk": r["risk"],
                "RSI": r["rsi"],
            })
        table = pd.DataFrame(rows)
        table["_signal_order"] = table["Signal"].map({"BUY": 0, "WAIT": 1, "SELL": 2})
        table = table.sort_values(["_signal_order", "Score / 100"], ascending=[True, False]).drop(columns="_signal_order")
        st.dataframe(
            table,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Latest close": st.column_config.NumberColumn(format="$%.4f"),
                "Score / 100": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d"),
                "7-day change": st.column_config.NumberColumn(format="%.2f%%"),
                "30-day change": st.column_config.NumberColumn(format="%.2f%%"),
                "RSI": st.column_config.NumberColumn(format="%.1f"),
            },
        )
    else:
        st.warning("No eligible assets returned enough daily history below the $75 price limit. Check data access and try refreshing.")

    st.subheader("What the signals mean")
    s1, s2, s3 = st.columns(3)
    s1.success("**BUY**\\n\\nA stronger setup passed several trend, momentum, and volume checks. Review risk and entry price.")
    s2.warning("**WAIT**\\n\\nSignals are mixed, price is extended, or confirmation is missing.")
    s3.error("**SELL**\\n\\nBearish conditions are aligned. Existing holders should review their exit plan.")

    st.divider()
    st.subheader("Asset details")
    available = list(all_results.keys())
    if available:
        chosen = st.selectbox(
            "Choose an asset",
            available,
            format_func=lambda symbol: f"{symbol} — {ASSET_INFO.get(symbol, (symbol, ''))[0]}"
        )
        kind, item = all_results[chosen]
        asset_name, asset_description = ASSET_INFO.get(chosen, (chosen, "Description not yet available."))
        st.markdown(f"### {asset_name} ({chosen})")
        st.caption(asset_description)
        d = item["data"]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=d.index, y=d["close"], mode="lines", name="Daily close", line=dict(width=2)))
        fig.add_trace(go.Scatter(x=d.index, y=d["SMA20"], mode="lines", name="20-day average", line=dict(width=1.5, dash="dot")))
        fig.add_trace(go.Scatter(x=d.index, y=d["SMA50"], mode="lines", name="50-day average", line=dict(width=1.5, dash="dash")))
        fig.update_layout(
            height=400, margin=dict(l=10, r=10, t=20, b=10),
            hovermode="x unified", legend=dict(orientation="h", y=1.08),
            xaxis_title=None, yaxis_title="Price (USD)",
        )
        fig.update_xaxes(showgrid=False)
        fig.update_yaxes(gridcolor="#edf1f6")
        st.plotly_chart(fig, use_container_width=True)

        a, b, c, dcol, e = st.columns(5)
        a.metric("Latest close", f"${item['price']:,.4f}")
        b.metric("Signal score", f"{item['score']}/100")
        c.metric("7-day change", f"{item['ret7']:+.2f}%")
        dcol.metric("RSI", f"{item['rsi']:.1f}")
        e.metric("Volatility (ATR%)", f"{item['atr_pct']:.2f}%")

        if item["signal"] == "BUY":
            st.success(f"**BUY — {chosen}** · {item['risk']} risk\\n\\n{item['explanation']}")
        elif item["signal"] == "SELL":
            st.error(f"**SELL — {chosen}** · {item['risk']} risk\\n\\n{item['explanation']}")
        else:
            st.warning(f"**WAIT — {chosen}** · {item['risk']} risk\\n\\n{item['explanation']}")

        st.write(f"**Average daily dollar volume:** ${item['avg_dollar_volume']:,.0f}")
        st.write(f"**Distance from 20-day average:** {item['distance_sma20']:.2f}%")
    else:
        st.info("Asset details will appear when eligible market data is available.")

    with st.expander("How the scanner works and its limitations"):
        st.markdown("""
        **Price filters**
        - Stocks: latest returned daily close must be strictly below $75.
        - Cryptocurrency: latest returned daily close must be strictly below $75 per coin/token.
        - HBAR has been removed.
        - The stock scanner checks a curated candidate pool and selects up to seven eligible symbols by average daily dollar volume. It does not scan every stock listed in the market.

        **Signal score**
        - Trend: price vs. 20-day average, 20-day vs. 50-day average, and 50-day average slope.
        - Momentum: RSI, MACD, and 7-day return.
        - Participation: volume compared with its 20-day average.
        - Risk/entry: ATR volatility and distance from the 20-day average.

        **Signal definitions**
        - BUY: score of at least 75 plus multiple trend, momentum, and volume confirmations.
        - SELL: aligned bearish conditions or a very weak score while below the 50-day average.
        - WAIT: all other conditions, including stretched prices or mixed signals.

        The score is a rule-based screening score, not a probability of profit. SELL is a review signal for existing holdings, not an order. No orders, transfers, or withdrawals can be initiated by this app.
        """)

    with st.expander("Data availability and diagnostics"):
        st.write("Crypto pairs that returned enough data and passed the price filter:")
        st.write(", ".join(crypto_results.keys()) if crypto_results else "None")
        st.write("Stock candidates with data errors:")
        st.write(", ".join(stock_errors.keys()) if stock_errors else "None")
        st.write("Crypto candidates with data errors:")
        st.write(", ".join(crypto_errors.keys()) if crypto_errors else "None")
        st.caption("A missing symbol may be unsupported by the selected Alpaca feed, lack sufficient history, or be unavailable under current data permissions.")

    st.caption(
        "Read-only monitor · No automatic buying or selling · Data cached for up to five minutes. "
        "A BUY/SELL/WAIT label is a screening result, not personalized financial advice."
    )


render_dashboard()
