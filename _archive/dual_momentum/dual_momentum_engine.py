# -*- coding: utf-8 -*-
"""雙動能配置模組（封存自 quant_engine.py，完整可運行副本）。

本模組由「日系名家純本金波段選股工作台」重構時，自 quant_engine.py 無損移出的
指數 ETF / 黃金 / 現金池專屬策略（Gary Antonacci 雙動能 × Faber 200MA 絕對動能），
保留完整函數結構與註解，可直接調用建立獨立網站/App。

標的池：VOO、QQQ（指數 ETF）；GLD、IAU（黃金）；SGOV（超短期國庫券現金停泊池）。
核心演算法：
  1. 絕對動能 Faber 200MA：Close > MA200 站上年線。
  2. 相對動能：6 個月報酬 (ret_126) 與 SGOV 比較，超額報酬 = ret_6m − SGOV ret_6m。
  3. 雙動能過關 abs_ok：站上 MA200 且跑贏 SGOV。
  4. 動能排名：momentum_score = (ret_63 + ret_126) / 2，由高至低排名。
  5. 建議倉位 assign_weights()：逆波動率風險平價（1/vol20），防禦訊號歸零移轉 SGOV。

輸入參數：records（每筆含 price/ma200/ret_63/ret_126/above_ma200）、sgov_ret_126。
輸出數據結構：records 回填 signal/market_regime/momentum_rank/
  excess_return_vs_sgov/suggested_weight_pct。
依賴套件：pandas、numpy、requests、yfinance。

用法：
    from dual_momentum_engine import analyze_macro, apply_dual_momentum, assign_weights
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
EXPECTED_SLIPPAGE_PCT = {"ETFs": 0.15, "Gold": 0.08, "Bonds": 0.08}

# ===== 訊號定義（雙動能配置，Gary Antonacci × Faber 200MA） =====
SIGNAL_MACRO_BUY = "🟢 雙動能配置買進"
SIGNAL_MACRO_HOLD = "🔵 雙動能持有・非首位"
SIGNAL_MACRO_NEUTRAL = "⚪ 動能不足・觀望"
SIGNAL_MACRO_PARK = "💵 現金停泊 SGOV"
SIGNAL_SGOV_POOL = "💵 現金停泊資金池"

# 明確看多訊號（僅這些才產生新買單與倉位）
BUY_SIGNALS = {SIGNAL_MACRO_BUY}

MODEL_LABEL = {"Macro": "🌍 雙動能配置與現金池 (ETF, Gold & SGOV)"}
CASH_PARKING_SYMBOLS = {"SGOV"}
CASH_PARKING_LABEL = "💵 現金停泊資金池"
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
    """ETF/黃金/現金池資料源：yfinance 優先，失敗 fallback 本地 CSV。離線只讀 CSV。"""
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
# ===== 單一標的分析（雙動能專屬） =====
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


def _analyze_macro(rec, ind):
    close = rec["price"]
    ma200 = rec["ma200"]
    atr = rec["atr14"]
    ret_63 = _last(ind["ret_63"])
    ret_126 = _last(ind["ret_126"])
    above_ma200 = close is not None and ma200 is not None and close > ma200

    rec["above_ma200"] = bool(above_ma200)
    rec["ma200_position"] = "🟢 站上年線" if above_ma200 else "⚪ 跌破年線"
    rec["ret_3m_pct"] = round2(ret_63 * 100.0) if ret_63 is not None else None
    rec["ret_6m_pct"] = round2(ret_126 * 100.0) if ret_126 is not None else None
    rec["momentum_score"] = round2((ret_63 + ret_126) / 2.0) if (ret_63 is not None and ret_126 is not None) else None
    rec["abs_ok"] = False  # 由 apply_dual_momentum 於得知 SGOV 6m 報酬後覆寫
    defense = ma200 if above_ma200 else round2(close * 0.96) if close else None
    _order_levels(rec, atr, defense=defense)
    return rec


def apply_dual_momentum(records, sgov_ret_126):
    """Gary Antonacci 雙動能：絕對動能（站上 MA200 + 跑贏 SGOV）+ 相對動能排名。"""
    macro_risk = [r for r in records if r["model"] == "Macro" and r["symbol"] not in CASH_PARKING_SYMBOLS]
    for r in macro_risk:
        beats_sgov = (
            r.get("ret_6m_pct") is not None and sgov_ret_126 is not None
            and r["ret_6m_pct"] > sgov_ret_126
        )
        r["excess_return_vs_sgov"] = round2(r["ret_6m_pct"] - sgov_ret_126) if (r.get("ret_6m_pct") is not None and sgov_ret_126 is not None) else None
        r["abs_ok"] = bool(r.get("above_ma200")) and beats_sgov

    ranked = sorted(
        macro_risk,
        key=lambda r: r.get("momentum_score") if r.get("momentum_score") is not None else -999.0,
        reverse=True,
    )
    for rank, r in enumerate(ranked, start=1):
        r["momentum_rank"] = rank

    chosen = next((r for r in ranked if r.get("abs_ok")), None)
    for r in macro_risk:
        if r is chosen:
            r["signal"] = SIGNAL_MACRO_BUY
            r["market_regime"] = "🟢 絕對動能通過"
        elif r.get("abs_ok"):
            r["signal"] = SIGNAL_MACRO_HOLD
            r["market_regime"] = "🟢 絕對動能通過"
        elif r.get("above_ma200"):
            r["signal"] = SIGNAL_MACRO_NEUTRAL
            r["market_regime"] = "⚪ 動能不足"
        else:
            r["signal"] = SIGNAL_MACRO_PARK
            r["market_regime"] = "⚪ 跌破年線・移轉 SGOV"

    for r in records:
        if r["symbol"] in CASH_PARKING_SYMBOLS:
            r["signal"] = SIGNAL_SGOV_POOL
            r["market_regime"] = "💵 現金停泊資金池"
    return records
# ===== 建議倉位（逆波動率風險平價 + 防守訊號歸零 → SGOV） =====
def assign_weights(records):
    for r in records:
        vol = r.get("volatility_20d_pct")
        inv_vol = 1.0 / max(vol, 0.5) if vol else 1.0 / 2.0
        r["_inv_vol"] = inv_vol
    freed = 0.0
    for r in records:
        if r["symbol"] in CASH_PARKING_SYMBOLS:
            continue
        if r.get("signal") not in BUY_SIGNALS:
            freed += r["_inv_vol"]
            r["_inv_vol"] = 0.0
    for r in records:
        if r["symbol"] in CASH_PARKING_SYMBOLS:
            r["_inv_vol"] += freed
    total = sum(r["_inv_vol"] for r in records)
    sgov_parking = 0.0
    for r in records:
        w = (r["_inv_vol"] / total * 100.0) if total > 0 else 0.0
        r["suggested_weight_pct"] = round2(w)
        r.pop("_inv_vol", None)
        if r["symbol"] in CASH_PARKING_SYMBOLS:
            sgov_parking = r["suggested_weight_pct"]
    return sgov_parking


def analyze_macro(symbol, name=None):
    """ETF/黃金/現金池專屬分析入口（對應原 quant_engine.analyze() 的 Macro 分支）。"""
    category = "ETFs" if symbol in ("VOO", "QQQ") else ("Gold" if symbol in ("GLD", "IAU") else "Bonds")
    df, source = load_market_data(symbol)
    if df is None or df.empty:
        return {
            "symbol": symbol, "name": name or symbol, "model": "Macro",
            "model_label": MODEL_LABEL.get("Macro", "Macro"), "category": category,
            "price": None, "change_pct": None, "data_source": "Failed",
            "data_source_status": "Failed", "signal": "⚪ 資料不足・觀望",
            "market_regime": "⚪ 資料不足", "suggested_weight_pct": 0.0,
        }
    ind = compute_indicators(df)
    rec = _base_record("Macro", symbol, name or symbol, category, ind, source)
    return _analyze_macro(rec, ind)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    records = [analyze_macro(s) for s in ("VOO", "QQQ", "GLD", "IAU", "SGOV")]
    sgov = next((r for r in records if r["symbol"] in CASH_PARKING_SYMBOLS), None)
    sgov_ret_126 = sgov.get("ret_6m_pct") if sgov else None
    apply_dual_momentum(records, sgov_ret_126)
    sgov_parking = assign_weights(records)
    print(f"SGOV 現金池停泊比例：{sgov_parking}%")
    for r in records:
        print(f"{r['symbol']}｜{r['signal']}｜Rank {r.get('momentum_rank')}｜倉位 {r.get('suggested_weight_pct')}%")


if __name__ == "__main__":
    main()

