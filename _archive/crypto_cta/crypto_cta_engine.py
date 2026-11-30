# -*- coding: utf-8 -*-
"""加密貨幣 CTA 波段模組（封存自 quant_engine.py，完整可運行副本）。

本模組由「日系名家純本金波段選股工作台」重構時，自 quant_engine.py 無損移出的
幣圈專屬策略邏輯，保留完整函數結構與註解，可直接調用建立獨立幣圈網站 / App。

核心演算法（劉承彥《CTA 111 技》唐奇安突破主軸）：
  1. 日線 MA60 牛熊濾網：Close > MA60 才進入牛市多頭區。
  2. CTA 六策投票 compute_cta_vote()：唐奇安 20 高低突破 / MA20 vs MA60 /
     MACD / RSI14 / Close vs MA20 / ADX 趨勢，多空票數 → cta_vote_score。
  3. 4H + 1D 共振：4 小時 Close > 4H MA20 視為共振（離線時為 N/A）。
  4. Taker 主動買盤比 compute_taker_buy_ratio()：近 5 日 Taker 買量 / 總量。
  5. 2.5x ATR 吊燈停損：chandelier = Highest_High_20d - 2.5 × ATR14。

輸入參數：symbol（如 "BTC-USD"）、name（選填中文名）。
輸出數據結構：dict（symbol/name/category/price/signal/market_regime/
  cta_vote_score/cta_vote_long/cta_vote_short/taker_buy_ratio_5d/
  chandelier_stop/breakout_entry_price/mtf_4h_1d_resonance/...）。
依賴套件：pandas、numpy、requests（幣圈走 Binance API，不需 yfinance）。

用法：
    from crypto_cta_engine import analyze_crypto
    rec = analyze_crypto("BTC-USD")
"""

import json
import math
import os
import sys

import numpy as np
import pandas as pd
import requests

OFFLINE_MODE = "--offline" in sys.argv

HISTORY_DIR = os.path.join(".", "data", "history")
MAX_HISTORY_ROWS = 1000
CUSTOM_ESTIMATES_PATH = os.path.join(".", "data", "custom_estimates.json")

# ===== 資料源常數 =====
BINANCE_KLINES_URL = "https://api.binance.com/api/v3/klines"
CRYPTO_BINANCE_SYMBOLS = {"BTC-USD": "BTCUSDT", "ETH-USD": "ETHUSDT", "SOL-USD": "SOLUSDT"}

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

# ===== 模型專屬參數 =====
CTA_CHANDELIER_ATR_MULT = 2.5     # 幣圈吊燈停損 = Highest_High_20d - 2.5 × ATR14
CTA_VOTE_THRESHOLD = 4            # CTA 六策看多票數門檻
CTA_TAKER_THRESHOLD = 50.0        # 幣安 Taker 主動買盤比門檻 (%)

# ===== 摩擦成本與滑點（單邊，百分比點） =====
EXPECTED_SLIPPAGE_PCT = {"Crypto": 0.20}

# ===== 訊號定義（加密貨幣，劉承彥 CTA 111） =====
SIGNAL_CRYPTO_BEAR = "🔴 熊市空頭防禦 (100% 空手轉現金)"
SIGNAL_CRYPTO_BULL = "🟢 牛市多頭區"
SIGNAL_CRYPTO_BUY = "🟢 CTA 順勢突破買進"
SIGNAL_CRYPTO_WATCH = "⚪ 牛市待突破・觀望"
SIGNAL_CRYPTO_STOP = "🔴 跌破吊燈停損・平倉"

MODEL_LABEL = {"Crypto": "🪙 加密 CTA (Crypto)"}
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
def fetch_binance_klines(symbol):
    """抓取幣安日 K（含 Taker 主動買盤欄位），回傳標準化 DataFrame。"""
    pair = CRYPTO_BINANCE_SYMBOLS.get(symbol)
    if not pair:
        return None
    resp = requests.get(
        BINANCE_KLINES_URL,
        params={"symbol": pair, "interval": "1d", "limit": 1000},
        timeout=15,
    )
    rows = resp.json()
    if not isinstance(rows, list) or not rows:
        return None
    cols = ["open_time", "open", "high", "low", "close", "volume", "close_time",
            "quote_vol", "trades", "taker_base", "taker_quote", "ignore"]
    df = pd.DataFrame(rows, columns=cols)
    df = df[["open_time", "open", "high", "low", "close", "volume", "taker_base", "taker_quote"]]
    df["Date"] = pd.to_datetime(df["open_time"].astype(int), unit="ms")
    for c in ("open", "high", "low", "close", "volume", "taker_base", "taker_quote"):
        df[c] = df[c].astype(float)
    df = df.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"})
    df = df[["Date", "Open", "High", "Low", "Close", "Volume", "taker_base", "taker_quote"]]
    return df.set_index("Date")


def fetch_binance_klines_4h(symbol):
    """抓取幣安 4 小時 K 線收盤價序列（供 4H MA20 濾網使用）。"""
    pair = CRYPTO_BINANCE_SYMBOLS.get(symbol)
    if not pair:
        return None
    try:
        resp = requests.get(
            BINANCE_KLINES_URL,
            params={"symbol": pair, "interval": "4h", "limit": 60},
            timeout=15,
        )
        rows = resp.json()
        if not isinstance(rows, list) or not rows:
            return None
        return [float(r[4]) for r in rows]
    except Exception:
        return None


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
    """幣圈資料源：Binance 日 K 優先，失敗 fallback 本地 CSV。離線只讀 CSV。"""
    source = "Local CSV Cache"
    df = None
    if not OFFLINE_MODE:
        try:
            df = fetch_binance_klines(symbol)
            if df is not None and not df.empty:
                save_history(symbol, df)
                source = "Binance Official API"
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


# ===== CTA 六策投票（劉承彥《CTA 111 技》唐奇安突破主軸） =====
def compute_cta_vote(ind):
    close = _last(ind["Close"])
    prev_high20 = _last(ind["high20"].shift(1))
    prev_low20 = _last(ind["low20"].shift(1))
    ma20 = _last(ind["ma20"])
    ma60 = _last(ind["ma60"])
    macd = _last(ind["macd"])
    macd_signal = _last(ind["macd_signal"])
    rsi = _last(ind["rsi14"])
    adx = _last(ind["adx"])
    plus_di = _last(ind["plus_di"])
    minus_di = _last(ind["minus_di"])

    long_v = 0
    short_v = 0
    # 1. 唐奇安 20 高/低突破
    if close is not None and prev_high20 is not None:
        if close >= prev_high20:
            long_v += 1
        elif prev_low20 is not None and close <= prev_low20:
            short_v += 1
    # 2. MA20 vs MA60
    if ma20 is not None and ma60 is not None:
        if ma20 > ma60:
            long_v += 1
        elif ma20 < ma60:
            short_v += 1
    # 3. MACD 線
    if macd is not None and macd_signal is not None:
        if macd > macd_signal:
            long_v += 1
        elif macd < macd_signal:
            short_v += 1
    # 4. RSI14
    if rsi is not None:
        if rsi > 50:
            long_v += 1
        elif rsi < 50:
            short_v += 1
    # 5. 收盤 vs MA20
    if close is not None and ma20 is not None:
        if close > ma20:
            long_v += 1
        elif close < ma20:
            short_v += 1
    # 6. ADX 趨勢
    if adx is not None and plus_di is not None and minus_di is not None:
        if adx > 20 and plus_di > minus_di:
            long_v += 1
        elif adx > 20 and minus_di > plus_di:
            short_v += 1
    return {"long": long_v, "short": short_v, "score": f"{long_v}/6 看多"}


def compute_taker_buy_ratio(ind):
    """近 5 日 Taker 主動買盤比（%）。無 taker 欄位時以「上漲日成交量佔比」代理。"""
    tail = ind.tail(5)
    if "taker_base" in ind.columns and "Volume" in ind.columns:
        buy = tail["taker_base"].sum()
        total = tail["Volume"].sum()
        return round2(buy / total * 100.0) if total else None
    if "Volume" in ind.columns and "Open" in ind.columns:
        up = (tail["Close"] > tail["Open"]).astype(float)
        buy = (tail["Volume"] * up).sum()
        total = tail["Volume"].sum()
        return round2(buy / total * 100.0) if total else None
    return None
# ===== 單一標的分析（幣圈專屬） =====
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


def _analyze_crypto(rec, ind):
    close = rec["price"]
    ma60 = rec["ma60"]
    atr = rec["atr14"]
    high20 = _last(ind["high20"])
    prev_high20 = _last(ind["high20"].shift(1))

    vote = compute_cta_vote(ind)
    taker = compute_taker_buy_ratio(ind)

    h4_closes = fetch_binance_klines_4h(rec["symbol"]) if not OFFLINE_MODE else None
    h4_close = h4_closes[-1] if h4_closes else None
    h4_ma20 = round2(sum(h4_closes[-20:]) / 20.0) if h4_closes and len(h4_closes) >= 20 else None
    h4_bull = (h4_close > h4_ma20) if (h4_close is not None and h4_ma20 is not None) else None

    daily_bull = (close is not None and ma60 is not None and close > ma60)
    chandelier = round2(high20 - CTA_CHANDELIER_ATR_MULT * atr) if high20 is not None and atr is not None else None
    broke_chandelier = chandelier is not None and close is not None and close < chandelier

    if close is None or ma60 is None:
        rec["signal"] = SIGNAL_CRYPTO_BEAR
        rec["market_regime"] = "🔴 熊市空頭防禦 (100% 空手轉現金)"
    elif close < ma60:
        rec["signal"] = SIGNAL_CRYPTO_BEAR
        rec["market_regime"] = "🔴 熊市空頭防禦 (100% 空手轉現金)"
    else:
        bull_zone = h4_bull if h4_bull is not None else True
        if not bull_zone:
            rec["signal"] = SIGNAL_CRYPTO_WATCH
            rec["market_regime"] = "🟡 日線多・4H 未共振"
        elif broke_chandelier:
            rec["signal"] = SIGNAL_CRYPTO_STOP
            rec["market_regime"] = "🟢 牛市多頭區"
        else:
            rec["market_regime"] = "🟢 牛市多頭區"
            breakout = prev_high20 is not None and close >= prev_high20
            taker_ok = taker is not None and taker > CTA_TAKER_THRESHOLD
            cta_entry = breakout or (vote["long"] >= CTA_VOTE_THRESHOLD and taker_ok)
            rec["signal"] = SIGNAL_CRYPTO_BUY if cta_entry else SIGNAL_CRYPTO_BULL

    _order_levels(rec, atr, defense=chandelier)

    rec["d1_ma60_filter"] = "🟢 站上 MA60" if daily_bull else "🔴 跌破 MA60"
    rec["cta_vote_score"] = vote["score"]
    rec["cta_vote_long"] = vote["long"]
    rec["cta_vote_short"] = vote["short"]
    rec["high20"] = round2(high20)
    rec["breakout_entry_price"] = round2(prev_high20) if prev_high20 is not None else rec["price"]
    rec["taker_buy_ratio_5d"] = taker
    rec["chandelier_stop"] = chandelier
    rec["mtf_4h_1d_resonance"] = (
        "✅ 4H+1D 共振" if h4_bull is True else
        ("❌ 4H 未共振" if h4_bull is False else "N/A (離線)")
    )
    rec["cta_breakout_price_20d"] = round2(prev_high20) if prev_high20 is not None else None
    return rec


def analyze_crypto(symbol, name=None):
    """幣圈專屬分析入口（對應原 quant_engine.analyze() 的 Crypto 分支）。"""
    category = "Crypto"
    df, source = load_market_data(symbol)
    if df is None or df.empty:
        return {
            "symbol": symbol, "name": name or symbol, "model": "Crypto",
            "model_label": MODEL_LABEL.get("Crypto", "Crypto"), "category": category,
            "price": None, "change_pct": None, "data_source": "Failed",
            "data_source_status": "Failed", "signal": "⚪ 資料不足・觀望",
            "market_regime": "⚪ 資料不足", "suggested_weight_pct": 0.0,
        }
    ind = compute_indicators(df)
    rec = _base_record("Crypto", symbol, name or symbol, category, ind, source)
    return _analyze_crypto(rec, ind)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for sym in ("BTC-USD", "ETH-USD", "SOL-USD"):
        rec = analyze_crypto(sym)
        print(
            f"{rec['symbol']}｜{rec['signal']}｜MA60 {rec.get('d1_ma60_filter')}｜"
            f"CTA {rec.get('cta_vote_score')}｜Taker {rec.get('taker_buy_ratio_5d')}%｜"
            f"吊燈停損 {rec.get('chandelier_stop')}｜共振 {rec.get('mtf_4h_1d_resonance')}"
        )


if __name__ == "__main__":
    main()

