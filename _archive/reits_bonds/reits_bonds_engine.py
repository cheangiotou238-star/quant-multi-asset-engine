# -*- coding: utf-8 -*-
"""收息與債券（REITs & Bonds）模組（封存自 quant_engine.py，完整可運行副本）。

本模組由「日系名家純本金波段選股工作台」重構時，自 quant_engine.py 無損移出的
收息信託與美債專屬策略邏輯，保留完整函數結構與註解，可直接調用建立獨立網站/App。

標的池：VNQ、O、0823.HK（REITs 殖利率利差）；TLT、IEF（10Y 美債殖利率乖離）。
核心演算法：
  1. REITs 殖利率利差 = 股息殖利率(%) − 10Y 美債殖利率(%)，利差 > 0 才收息買進。
  2. Bonds 利差 = 10Y 美債殖利率 − 其 200 日均值（乖離，點）。
  3. MA200 年線生命線：Close > MA200 才站上年線；跌破年線暫停買進。
  4. 防守止損：站上年線以 MA200 為生命線，跌破年線以 Close × 0.97 防守緩衝。

輸入參數：symbol（如 "VNQ"/"TLT"）、name（中文名）、macro（fetch_macro_overview 結果）。
輸出數據結構：dict（symbol/name/category/price/signal/market_regime/
  dividend_yield_pct/yield_spread/yield_spread_label/ma200_position/
  current_defense_sl/take_profit_price/...）。
依賴套件：pandas、numpy、requests、yfinance。

用法：
    from reits_bonds_engine import analyze_income, fetch_macro_overview
    macro = fetch_macro_overview()
    rec = analyze_income("VNQ", "美國房地產ETF (VNQ)", macro)
"""

import json
import math
import os
import sys

import numpy as np
import pandas as pd
import requests
import yfinance as yf

OFFLINE_MODE = "--offline" in sys.argv

HISTORY_DIR = os.path.join(".", "data", "history")
MAX_HISTORY_ROWS = 1000
CUSTOM_ESTIMATES_PATH = os.path.join(".", "data", "custom_estimates.json")

# ===== 資料源常數 =====
MACRO_TICKERS = {"^TNX": "us10y_yield", "DX-Y.NYB": "dxy", "^VIX": "vix"}
FNG_API_URL = "https://api.alternative.me/fng/?limit=1"

# ===== 技術指標週期 =====
ATR_PERIOD = 14
RSI_PERIOD = 14
MA_LONG_PERIOD = 200
DONCHIAN_PERIOD = 20
ENDO_MA = 25
ICHIMOKU_TENKAN = 9
ICHIMOKU_KIJUN = 26
ICHIMOKU_SENKOU_B = 52
ICHIMOKU_SHIFT = 26
MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9

# ===== 摩擦成本與滑點（單邊，百分比點） =====
EXPECTED_SLIPPAGE_PCT = {"REITs": 0.15, "Bonds": 0.08}

# ===== 訊號定義（收息與債券，無風險利差 × 200MA） =====
SIGNAL_INCOME_BUY = "🟢 收息配置買進"
SIGNAL_INCOME_PAUSE = "⚪ 跌破年線・暫停收息買進 (資金停泊 SGOV)"
SIGNAL_INCOME_HOLD = "🔵 收息續抱・利差未達標"

MODEL_LABEL = {"Income": "🏢 收息與債券 (REITs & Bonds)"}

# 保底基準基本面（REITs，殖利率 + PBR；Bonds 無殖利率，走 10Y 乖離模型）
FUNDAMENTAL_FALLBACK = {
    "VNQ": {"priceToBook": 2.15, "trailingAnnualDividendYield": 0.038,
            "trailingPE": 30.09, "marketCap": 34_000_000_000, "heldPercentInsiders": 0.0},
    "O": {"priceToBook": 1.3776, "trailingAnnualDividendYield": 0.0568,
          "trailingPE": 39.44, "marketCap": 54_483_238_912, "heldPercentInsiders": 0.0012},
    "0823.HK": {"priceToBook": 0.6912, "trailingAnnualDividendYield": 0.0638,
                "marketCap": 103_352_803_328, "heldPercentInsiders": 0.0011},
}
# ===== 數值工具 =====
def to_float(v):
    """安全轉 float，失敗或非有限數回傳 None。"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _last(s, k=-1):
    """取 Series 最後第 k 筆（k=-1 為最新），資料不足回傳 None。"""
    if s is None or len(s) == 0:
        return None
    try:
        return to_float(s.iloc[k])
    except Exception:
        return None


def round2(v):
    if v is None:
        return None
    return round(v, 2)


# ===== 技術指標 =====
def compute_rsi(close, period=RSI_PERIOD):
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def compute_atr(high, low, close, period=ATR_PERIOD):
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def compute_macd(close, fast=MACD_FAST, slow=MACD_SLOW, signal=MACD_SIGNAL):
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    macd = ema_fast - ema_slow
    macd_signal = macd.ewm(span=signal, adjust=False).mean()
    macd_hist = macd - macd_signal
    return macd, macd_signal, macd_hist


def compute_adx(high, low, close, period=14):
    up = high.diff()
    down = -low.diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=high.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=high.index)
    atr = compute_atr(high, low, close, period)
    plus_di = 100.0 * plus_dm.ewm(alpha=1.0 / period, adjust=False).mean() / atr
    minus_di = 100.0 * minus_dm.ewm(alpha=1.0 / period, adjust=False).mean() / atr
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    adx = dx.ewm(alpha=1.0 / period, adjust=False).mean()
    return adx, plus_di, minus_di


def compute_ichimoku(high, low):
    tenkan = (high.rolling(ICHIMOKU_TENKAN).max() + low.rolling(ICHIMOKU_TENKAN).min()) / 2.0
    kijun = (high.rolling(ICHIMOKU_KIJUN).max() + low.rolling(ICHIMOKU_KIJUN).min()) / 2.0
    senkou_a = ((tenkan + kijun) / 2.0).shift(ICHIMOKU_SHIFT)
    senkou_b = (
        (high.rolling(ICHIMOKU_SENKOU_B).max() + low.rolling(ICHIMOKU_SENKOU_B).min()) / 2.0
    ).shift(ICHIMOKU_SHIFT)
    return tenkan, kijun, senkou_a, senkou_b


def compute_indicators(df):
    """將 OHLCV 轉為策略所需技術指標 DataFrame。"""
    out = df.copy()
    out["Close"] = out["Close"].astype(float)
    out["High"] = out["High"].astype(float)
    out["Low"] = out["Low"].astype(float)
    out["Open"] = out["Open"].astype(float)
    if "Volume" in out.columns:
        out["Volume"] = out["Volume"].astype(float)
    close = out["Close"]
    out["ma20"] = close.rolling(20).mean()
    out["ma25"] = close.rolling(ENDO_MA).mean()
    out["ma60"] = close.rolling(60).mean()
    out["ma200"] = close.rolling(MA_LONG_PERIOD).mean()
    out["ma25_20d_ago"] = out["ma25"].shift(20)
    out["rsi14"] = compute_rsi(close, RSI_PERIOD)
    out["atr14"] = compute_atr(out["High"], out["Low"], close, ATR_PERIOD)
    out["high20"] = out["High"].rolling(DONCHIAN_PERIOD).max()
    out["low20"] = out["Low"].rolling(DONCHIAN_PERIOD).min()
    out["macd"], out["macd_signal"], out["macd_hist"] = compute_macd(close)
    out["tenkan"], out["kijun"], out["senkou_a"], out["senkou_b"] = compute_ichimoku(out["High"], out["Low"])
    out["adx"], out["plus_di"], out["minus_di"] = compute_adx(out["High"], out["Low"], close)
    out["ret_63"] = close.pct_change(63)
    out["ret_126"] = close.pct_change(126)
    out["vol20"] = close.pct_change().rolling(20).std()
    return out
# ===== 資料抓取與快取 =====
def fetch_yfinance_history(symbol):
    """抓取 yfinance 2 年日 K（OHLCV），回傳標準化 DataFrame。"""
    data = yf.download(symbol, period="2y", interval="1d", auto_adjust=False, progress=False)
    if data is None or data.empty:
        return None
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)
    data = data.reset_index()
    data.columns = [str(c) for c in data.columns]
    rename = {}
    for c in data.columns:
        low = c.lower()
        if low == "date":
            rename[c] = "Date"
        elif low == "open":
            rename[c] = "Open"
        elif low == "high":
            rename[c] = "High"
        elif low == "low":
            rename[c] = "Low"
        elif low == "close":
            rename[c] = "Close"
        elif low == "volume":
            rename[c] = "Volume"
    data = data.rename(columns=rename)
    keep = [c for c in ("Date", "Open", "High", "Low", "Close", "Volume") if c in data.columns]
    data = data[keep]
    data["Date"] = pd.to_datetime(data["Date"])
    return data.set_index("Date")


def load_local_history_csv(symbol):
    path = os.path.join(HISTORY_DIR, f"{symbol}.csv")
    if not os.path.exists(path):
        return None
    try:
        df = pd.read_csv(path)
        df["Date"] = pd.to_datetime(df["Date"])
        return df.set_index("Date")
    except Exception:
        return None


def save_history(symbol, df):
    if df is None or df.empty:
        return
    keep = ["Open", "High", "Low", "Close", "Volume"]
    extra = [c for c in ("taker_base", "taker_quote") if c in df.columns]
    out = df[keep + extra].copy()
    out = out.dropna(subset=["Close"])
    out = out[~out.index.duplicated(keep="first")].sort_index()
    if len(out) > MAX_HISTORY_ROWS:
        out = out.tail(MAX_HISTORY_ROWS)
    os.makedirs(HISTORY_DIR, exist_ok=True)
    out.to_csv(os.path.join(HISTORY_DIR, f"{symbol}.csv"), encoding="utf-8")


def load_market_data(symbol):
    """收息/債券資料源：yfinance 優先，失敗 fallback 本地 CSV。離線只讀 CSV。"""
    source = "Local CSV Cache"
    df = None
    if not OFFLINE_MODE:
        try:
            df = fetch_yfinance_history(symbol)
            if df is not None and not df.empty:
                save_history(symbol, df)
                source = "Yahoo Finance (Live)"
        except Exception:
            df = None
    if df is None or df.empty:
        df = load_local_history_csv(symbol)
        source = "Local CSV Cache"
    return df, source


def _load_custom_estimates():
    if not os.path.exists(CUSTOM_ESTIMATES_PATH):
        return {}
    try:
        with open(CUSTOM_ESTIMATES_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def load_fundamentals(symbol):
    """基本面：離線用 FUNDAMENTAL_FALLBACK；線上再以 yfinance info 覆寫。"""
    info = dict(FUNDAMENTAL_FALLBACK.get(symbol, {}))
    if not OFFLINE_MODE:
        try:
            live = yf.Ticker(symbol).info or {}
            for k in (
                "trailingEps", "forwardEps", "revenueGrowth", "earningsGrowth",
                "operatingMargins", "forwardPE", "priceToBook",
                "trailingAnnualDividendYield", "trailingPE", "marketCap",
                "heldPercentInsiders",
            ):
                if live.get(k) is not None:
                    info[k] = live[k]
        except Exception:
            pass
    return info


def _earnings_date(symbol):
    est = _load_custom_estimates()
    overrides = est.get("overrides", {})
    item = overrides.get(symbol, {})
    return item.get("earnings_date")


# ===== 巨觀概覽（10Y 美債 / DXY / VIX / 幣圈恐慌貪婪） =====
def vix_zone(vix):
    if vix is None:
        return None
    if vix < 15:
        return "低波"
    if vix <= 25:
        return "正常"
    return "高波恐慌"


def fetch_macro_overview():
    overview = {
        "us10y_yield": None,
        "dxy": None,
        "vix": None,
        "vix_zone": None,
        "crypto_fear_greed": None,
        "crypto_fear_greed_classification": None,
        "us10y_200d_mean": None,
    }
    if OFFLINE_MODE:
        return overview
    for ticker, key in MACRO_TICKERS.items():
        try:
            df = yf.download(ticker, period="1y", interval="1d", progress=False)
            if df is not None and not df.empty:
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                close = df["Close"].astype(float)
                overview[key] = round2(float(close.iloc[-1]))
                if key == "us10y_yield" and len(close) >= 200:
                    overview["us10y_200d_mean"] = round2(float(close.tail(200).mean()))
        except Exception:
            continue
    try:
        resp = requests.get(FNG_API_URL, timeout=10)
        payload = resp.json()
        data = payload.get("data") or []
        if data:
            item = data[0]
            overview["crypto_fear_greed"] = to_float(item.get("value"))
            overview["crypto_fear_greed_classification"] = item.get("value_classification")
    except Exception:
        pass
    overview["vix_zone"] = vix_zone(overview["vix"])
    return overview
# ===== 單一標的分析（收息與債券專屬） =====
def _base_record(model, symbol, name, category, ind, source):
    close = _last(ind["Close"])
    prev_close = _last(ind["Close"].shift(1))
    atr = _last(ind["atr14"])
    vol = _last(ind["vol20"])
    price = round2(close)
    change_pct = round2((close / prev_close - 1.0) * 100.0) if close and prev_close else None
    slip = EXPECTED_SLIPPAGE_PCT.get(category, 0.15)
    return {
        "symbol": symbol,
        "name": name,
        "model": model,
        "model_label": MODEL_LABEL.get(model, model),
        "category": category,
        "price": price,
        "change_pct": change_pct,
        "data_source": source,
        "data_source_status": "Live" if "Live" in source else "Cached",
        "signal": None,
        "market_regime": None,
        "suggested_weight_pct": 0.0,
        "ma20": round2(_last(ind["ma20"])),
        "ma25": round2(_last(ind["ma25"])),
        "ma60": round2(_last(ind["ma60"])),
        "ma200": round2(_last(ind["ma200"])),
        "rsi14": round2(_last(ind["rsi14"])),
        "atr14": round2(atr),
        "high20": round2(_last(ind["high20"])),
        "volatility_20d_pct": round2(vol * 100.0) if vol is not None else None,
        "breakout_entry_price": price,
        "ideal_buy_price": price,
        "current_defense_sl": None,
        "stop_loss_price": None,
        "take_profit_price": None,
        "trailing_stop_price": None,
        "stress_slippage_pct": slip,
        "earnings_date": _earnings_date(symbol),
    }


def _order_levels(rec, atr, defense=None, tp_mult=3.0, trailing_mult=2.2):
    """填入括號單三價：防守止損 / 目標停利 / 移動停利。"""
    price = rec["price"]
    rec["current_defense_sl"] = round2(defense)
    rec["stop_loss_price"] = round2(defense)
    if price is not None and atr is not None:
        rec["take_profit_price"] = round2(price + tp_mult * atr)
        rec["trailing_stop_price"] = round2(price - trailing_mult * atr)


def _analyze_income(rec, ind, info, macro):
    close = rec["price"]
    ma200 = rec["ma200"]
    atr = rec["atr14"]
    category = rec["category"]

    dy_frac = to_float(info.get("trailingAnnualDividendYield"))
    us10y = macro.get("us10y_yield")
    dy_pct = round2(dy_frac * 100.0) if dy_frac is not None else None

    if category == "Bonds":
        # 美債看 10Y 殖利率相對 200 日均值之乖離
        us10y_mean = macro.get("us10y_200d_mean")
        spread = round2(us10y - us10y_mean) if (us10y is not None and us10y_mean is not None) else None
    else:
        spread = round2(dy_pct - us10y) if (dy_pct is not None and us10y is not None) else None

    if close is None or ma200 is None:
        rec["signal"] = SIGNAL_INCOME_PAUSE
        rec["market_regime"] = "⚪ 跌破年線"
    elif close < ma200:
        rec["signal"] = SIGNAL_INCOME_PAUSE
        rec["market_regime"] = "⚪ 跌破年線"
    else:
        rec["market_regime"] = "🟢 站上年線"
        if category == "Bonds":
            # 長債站回生命線（Close > MA200）即視為可配置
            rec["signal"] = SIGNAL_INCOME_BUY
        else:
            attractive = spread is not None and spread > 0.0
            rec["signal"] = SIGNAL_INCOME_BUY if attractive else SIGNAL_INCOME_HOLD

    # 防守止損：站上年線者以 MA200 為生命線，跌破年線者以 3% 防守緩衝
    defense = ma200 if (close is not None and ma200 is not None and close > ma200) else round2(close * 0.97) if close else None
    _order_levels(rec, atr, defense=defense, tp_mult=2.0, trailing_mult=1.5)

    rec["dividend_yield_pct"] = dy_pct
    rec["yield_spread"] = spread
    rec["yield_spread_label"] = "10Y 乖離 (點)" if category == "Bonds" else "殖利率利差 (%)"
    rec["ma200_position"] = "🟢 站上年線" if (close is not None and ma200 is not None and close > ma200) else "⚪ 跌破年線"
    return rec


def analyze_income(symbol, name=None, macro=None):
    """收息/債券專屬分析入口（對應原 quant_engine.analyze() 的 Income 分支）。"""
    macro = macro or {}
    category = "Bonds" if symbol in ("TLT", "IEF") else "REITs"
    df, source = load_market_data(symbol)
    if df is None or df.empty:
        return {
            "symbol": symbol, "name": name or symbol, "model": "Income",
            "model_label": MODEL_LABEL.get("Income", "Income"), "category": category,
            "price": None, "change_pct": None, "data_source": "Failed",
            "data_source_status": "Failed", "signal": "⚪ 資料不足・觀望",
            "market_regime": "⚪ 資料不足", "suggested_weight_pct": 0.0,
        }
    ind = compute_indicators(df)
    rec = _base_record("Income", symbol, name or symbol, category, ind, source)
    info = load_fundamentals(symbol)
    return _analyze_income(rec, ind, info, macro)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    macro = fetch_macro_overview()
    for sym, nm in (
        ("VNQ", "美國房地產ETF (VNQ)"),
        ("O", "Realty Income月配息信託 (O)"),
        ("0823.HK", "領展房產基金 (0823.HK)"),
        ("TLT", "20年期美債ETF (TLT)"),
        ("IEF", "7-10年期美債ETF (IEF)"),
    ):
        rec = analyze_income(sym, nm, macro)
        print(
            f"{rec['symbol']}｜{rec['signal']}｜殖利率 {rec.get('dividend_yield_pct')}%｜"
            f"利差 {rec.get('yield_spread')}｜MA200 {rec.get('ma200_position')}｜"
            f"止損 {rec.get('current_defense_sl')}"
        )


if __name__ == "__main__":
    main()

