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
