import os
from datetime import datetime, timedelta, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from alpaca.data.historical import StockHistoricalDataClient, CryptoHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.data.enums import DataFeed

# Read-only market monitor. No order submission functions are used.
DEFAULT_ASSETS = [
    {"symbol": "XRP/USD", "kind": "Crypto"},
    {"symbol": "HBAR/USD", "kind": "Crypto"},
    {"symbol": "BTC/USD", "kind": "Crypto"},
    {"symbol": "SOFI", "kind": "Stock"},
    {"symbol": "NVDA", "kind": "Stock"},
]
CAPITAL_BUDGET = 100.00

st.set_page_config(page_title="Investment Monitor", page_icon="📈", layout="wide")

st.markdown("""
<style>
.block-container {max-width: 1400px; padding-top: 2rem; padding-bottom: 3rem;}
[data-testid="stMetric"] {background: #f7f9fc; border: 1px solid #e8edf4; padding: 14px 16px; border-radius: 14px;}
[data-testid="stMetricLabel"] {color: #526174;}
h1, h2, h3 {letter-spacing: -0.025em;}
.small-note {color: #64748b; font-size: .88rem;}
</style>
""", unsafe_allow_html=True)

st.title("Investment Monitor")
st.caption("A simple, read-only dashboard for stocks and cryptocurrency. You make every trading decision.")

key = st.secrets.get("APCA_API_KEY_ID", os.getenv("APCA_API_KEY_ID", ""))
secret = st.secrets.get("APCA_API_SECRET_KEY", os.getenv("APCA_API_SECRET_KEY", ""))

with st.sidebar:
    st.header("Your settings")
    st.metric("Capital you told us is available", "$100.00")
    st.caption("This is a planning figure, not a live brokerage balance.")
    st.divider()
    st.subheader("Assets to monitor")
    default_symbols = [x["symbol"] for x in DEFAULT_ASSETS]
    selected = st.multiselect("Choose up to five", default_symbols, default=default_symbols, max_selections=5)
    st.caption("The initial shortlist is a starting watchlist, not a recommendation to buy.")
    refresh = st.button("Refresh market data", use_container_width=True)

if not key or not secret:
    st.warning("Connect your Alpaca API credentials to load market data. Add APCA_API_KEY_ID and APCA_API_SECRET_KEY as app secrets in your dashboard host. Do not paste keys into this code.")
    st.info("The dashboard layout is ready. No trades can be placed from this application.")
    st.stop()

stock_client = StockHistoricalDataClient(key, secret)
crypto_client = CryptoHistoricalDataClient(key, secret)

@st.cache_data(ttl=300, show_spinner=False)
def load_stock(symbol):
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=120)
    req = StockBarsRequest(
        symbol_or_symbols=symbol, timeframe=TimeFrame.Day,
        start=start, end=end, limit=100, feed=DataFeed.IEX
    )
    df = stock_client.get_stock_bars(req).df
    if df.empty:
        return pd.DataFrame()
    try:
        df = df.xs(symbol, level="symbol")
    except Exception:
        pass
    return df.sort_index()

@st.cache_data(ttl=300, show_spinner=False)
def load_crypto(symbol):
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=120)
    req = CryptoBarsRequest(
        symbol_or_symbols=symbol, timeframe=TimeFrame.Day,
        start=start, end=end, limit=100
    )
    df = crypto_client.get_crypto_bars(req).df
    if df.empty:
        return pd.DataFrame()
    try:
        df = df.xs(symbol, level="symbol")
    except Exception:
        pass
    return df.sort_index()

def assess(df):
    if df.empty or "close" not in df or len(df) < 50:
        return None
    d = df.copy()
    close = d["close"].astype(float)
    d["SMA20"] = close.rolling(20).mean()
    d["SMA50"] = close.rolling(50).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, pd.NA)
    d["RSI14"] = 100 - (100 / (1 + rs))
    latest = d.iloc[-1]
    price = float(latest["close"])
    sma20, sma50 = float(latest["SMA20"]), float(latest["SMA50"])
    rsi = float(latest["RSI14"]) if pd.notna(latest["RSI14"]) else 50.0
    ret7 = (price / float(close.iloc[-8]) - 1) * 100 if len(close) >= 8 else 0.0
    ret30 = (price / float(close.iloc[-31]) - 1) * 100 if len(close) >= 31 else 0.0

    if price > sma20 > sma50 and 45 <= rsi <= 68 and ret7 > 0:
        label = "BUY WATCH"
        reason = "The longer and shorter trends agree and recent momentum is positive. Wait for your planned entry; this is not a buy instruction."
        color = "green"
    elif price < sma50 or rsi >= 75:
        label = "AVOID"
        reason = "The trend is weak or the asset may be overheated. Avoid chasing it and reassess after conditions improve."
        color = "red"
    else:
        label = "WAIT"
        reason = "The signals are mixed. There is not enough confirmation for a favorable setup."
        color = "orange"
    return {
        "price": price, "sma20": sma20, "sma50": sma50, "rsi": rsi,
        "ret7": ret7, "ret30": ret30, "label": label, "reason": reason,
        "data": d, "color": color
    }

rows = []
details = {}
progress = st.progress(0, text="Loading selected market data…")
assets = [x for x in DEFAULT_ASSETS if x["symbol"] in selected]
for i, asset in enumerate(assets):
    symbol, kind = asset["symbol"], asset["kind"]
    try:
        frame = load_crypto(symbol) if kind == "Crypto" else load_stock(symbol)
        result = assess(frame)
        if result:
            details[symbol] = result
            rows.append({
                "Asset": symbol, "Type": kind, "Last daily close": result["price"],
                "7-day change": result["ret7"], "30-day change": result["ret30"],
                "Status": result["label"], "RSI": result["rsi"]
            })
        else:
            rows.append({"Asset": symbol, "Type": kind, "Last daily close": None,
                         "7-day change": None, "30-day change": None,
                         "Status": "DATA UNAVAILABLE", "RSI": None})
    except Exception as exc:
        rows.append({"Asset": symbol, "Type": kind, "Last daily close": None,
                     "7-day change": None, "30-day change": None,
                     "Status": "DATA UNAVAILABLE", "RSI": None})
        details[symbol] = {"error": str(exc)}
    progress.progress((i + 1) / max(len(assets), 1), text=f"Checked {symbol}")
progress.empty()

now = datetime.now().astimezone()
c1, c2, c3 = st.columns(3)
c1.metric("Planning capital", "$100.00")
c2.metric("Assets selected", f"{len(assets)} / 5")
c3.metric("Last dashboard refresh", now.strftime("%b %d · %I:%M %p %Z"))
st.caption("Prices shown are the latest available daily close returned by Alpaca, not guaranteed streaming quotes. Stock and crypto data availability may differ.")

st.subheader("Your watchlist")
if rows:
    table = pd.DataFrame(rows)
    st.dataframe(
        table,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Last daily close": st.column_config.NumberColumn(format="$%.4f"),
            "7-day change": st.column_config.NumberColumn(format="%.2f%%"),
            "30-day change": st.column_config.NumberColumn(format="%.2f%%"),
            "RSI": st.column_config.NumberColumn(format="%.1f"),
        }
    )
else:
    st.info("Choose at least one asset in the sidebar.")

st.subheader("Understand the status")
a, b, c = st.columns(3)
a.success("**BUY WATCH**\n\nSeveral trend conditions are favorable. Review the risk and your entry plan; this is not an instruction to buy.")
b.warning("**WAIT**\n\nSignals are mixed. No need to rush.")
c.error("**AVOID**\n\nTrend or momentum risk is elevated. Revisit later.")

st.divider()
st.subheader("Price chart and plain-English explanation")
available = [s for s in selected if s in details and "data" in details[s]]
if available:
    chosen = st.selectbox("Choose an asset", available)
    item = details[chosen]
    d = item["data"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=d.index, y=d["close"], mode="lines", name="Daily close", line=dict(width=2)))
    fig.add_trace(go.Scatter(x=d.index, y=d["SMA20"], mode="lines", name="20-day trend", line=dict(width=1.5, dash="dot")))
    fig.add_trace(go.Scatter(x=d.index, y=d["SMA50"], mode="lines", name="50-day trend", line=dict(width=1.5, dash="dash")))
    fig.update_layout(height=390, margin=dict(l=10,r=10,t=20,b=10), hovermode="x unified",
                      legend=dict(orientation="h", y=1.08), xaxis_title=None, yaxis_title="Price (USD)")
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#edf1f6")
    st.plotly_chart(fig, use_container_width=True)
    x1, x2, x3, x4 = st.columns(4)
    x1.metric("Last daily close", f"${item['price']:,.4f}")
    x2.metric("7-day change", f"{item['ret7']:+.2f}%")
    x3.metric("30-day change", f"{item['ret30']:+.2f}%")
    x4.metric("Momentum (RSI)", f"{item['rsi']:.1f}/100")
    if item["label"] == "BUY WATCH":
        st.success(f"**{item['label']} — {chosen}**\n\n{item['reason']}")
    elif item["label"] == "AVOID":
        st.error(f"**{item['label']} — {chosen}**\n\n{item['reason']}")
    else:
        st.warning(f"**{item['label']} — {chosen}**\n\n{item['reason']}")
    st.caption("The moving averages and RSI are simple screening indicators. They do not predict future prices or account for news, liquidity, fees, taxes, or your personal circumstances.")
else:
    st.info("No selected assets currently have enough returned daily history for the chart and trend checks. Check symbol/data availability and try again.")

with st.expander("How the status is calculated"):
    st.write("""
    - **BUY WATCH:** price above the 20-day average, 20-day average above the 50-day average, RSI between 45 and 68, and positive 7-day change.
    - **AVOID:** price below the 50-day average or RSI at/above 75.
    - **WAIT:** everything else, including insufficient data.

    These are transparent screening rules, not personalized investment advice or guaranteed entry signals. No orders are sent.
    """)

st.caption("Read-only monitor · No automatic buying or selling · Data refresh is manual or when the page reloads.")
