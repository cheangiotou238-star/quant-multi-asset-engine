# -*- coding: utf-8 -*-
"""日系名家純本金波段選股引擎（聚焦版）。

重構原則：
    主網站已重塑為《日系名家純本金波段選股工作台》，本引擎 main() 只執行
    「個股 (Stocks)」的日系三大名家波段策略。Crypto / Income / Macro 與執行
    橋接器已無損封存至 _archive/（完整可運行副本），原完整快照見
    _archive/quant_engine.full_original.py。

    Stocks (NVDA / AAPL / 2330.TW) → 遠藤洋 MA25 上升趨勢 × 茂爺爺日線三合一 × 森口亮估值

輸出：
    ./public/data/latest_signals.json 與 ./data/latest_signals.json（雙路徑同步輸出，供前端讀取）
    ./data/signal_ledger.csv（歷史訊號帳本，以 date + symbol 去重）
"""

import datetime
import json
import math
import os
import sys

import pandas as pd
import yfinance as yf

from config import (
    ASSET_UNIVERSE,
    FINE_CATEGORY_OF_SYMBOL,
    MODEL_LABEL,
    FUNDAMENTAL_FALLBACK,
)

OFFLINE_MODE = "--offline" in sys.argv

HISTORY_DIR = os.path.join(".", "data", "history")
OUTPUT_DIR = os.path.join(".", "public", "data")
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "latest_signals.json")
# Hostinger 根目錄直接載入根 index.html，前端會依序抓 public/data/ 與 data/，
# 故最新訊號需同時輸出到兩處，避免前端抓 data/latest_signals.json 時得到 404 HTML。
ROOT_OUTPUT_FILE = os.path.join(".", "data", "latest_signals.json")
LEDGER_FILE = os.path.join(".", "data", "signal_ledger.csv")
CUSTOM_ESTIMATES_PATH = os.path.join(".", "data", "custom_estimates.json")

MAX_HISTORY_ROWS = 1000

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
STOCK_DEFENSE_ATR_MULT = 2.0      # 個股 ATR 防守 = Close - 2.0 × ATR14
RULE_OF_40_THRESHOLD = 40.0
DEFAULT_BASE_PER = 15.0

# ===== 摩擦成本與滑點（單邊，百分比點） =====
EXPECTED_SLIPPAGE_PCT = {"Stocks": 0.15}

# ===== 訊號定義（個股・日系三大名家波段策略） =====
SIGNAL_STOCK_WATCH = "⚪ 趨勢未立・觀望"
SIGNAL_STOCK_BUY = "🟢 遠藤洋趨勢買進"
SIGNAL_STOCK_HOLD = "🔵 趨勢多頭・續抱"
SIGNAL_STOCK_STOP = "🔴 跌破防守・停損出場"

LEDGER_COLUMNS = [
    "date", "symbol", "model", "close_price", "signal", "suggested_weight_pct",
    "rule_of_40", "target_price_2", "floor_price", "yield_spread",
    "momentum_rank", "cta_vote_score",
]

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
    out["macd"], out["macd_signal"], out["macd_hist"] = compute_macd(close)
    out["tenkan"], out["kijun"], out["senkou_a"], out["senkou_b"] = compute_ichimoku(out["High"], out["Low"])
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
    out = df[["Open", "High", "Low", "Close", "Volume"]].copy()
    out = out.dropna(subset=["Close"])
    out = out[~out.index.duplicated(keep="first")].sort_index()
    if len(out) > MAX_HISTORY_ROWS:
        out = out.tail(MAX_HISTORY_ROWS)
    os.makedirs(HISTORY_DIR, exist_ok=True)
    out.to_csv(os.path.join(HISTORY_DIR, f"{symbol}.csv"), encoding="utf-8")


def load_market_data(symbol):
    """抓取 yfinance 2 年日 K，失敗回退本地 CSV。離線模式只讀本地 CSV。"""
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


# ===== 森口亮估值（40% 法則 / 目標價② / 預測低點） =====
def compute_moriguchi_valuation(symbol, info):
    est = _load_custom_estimates().get("overrides", {}).get(symbol, {})
    base_per = to_float(est.get("base_per")) or DEFAULT_BASE_PER
    per_low = to_float(est.get("per_low_avg")) or (base_per * 0.6)

    eps = to_float(info.get("trailingEps"))
    eps_next = to_float(info.get("forwardEps")) or eps
    growth = to_float(info.get("earningsGrowth")) or to_float(info.get("revenueGrowth")) or 0.0
    rev_growth = to_float(info.get("revenueGrowth")) or growth
    op_margin = to_float(info.get("operatingMargins")) or 0.0

    rule_of_40 = round2((rev_growth + op_margin) * 100.0)
    # 森口亮正統：目標價 = EPS × 合理PER（不疊加過度成長複利，避免估值失真）
    target_price_2 = round2(eps_next * base_per) if eps_next else None
    floor_price = round2(eps * per_low) if eps else None
    return {
        "rule_of_40": rule_of_40,
        "rule_of_40_pass": rule_of_40 is not None and rule_of_40 >= RULE_OF_40_THRESHOLD,
        "target_price_2": target_price_2,
        "floor_price": floor_price,
        "base_per": round2(base_per),
    }


# ===== 單一標的分析（個股・日系三大名家波段） =====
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


def _analyze_stocks(rec, ind, info):
    close = rec["price"]
    ma25 = rec["ma25"]
    ma25_ago = _last(ind["ma25_20d_ago"])
    rsi = rec["rsi14"]
    atr = rec["atr14"]
    macd_hist = _last(ind["macd_hist"])
    senkou_a = _last(ind["senkou_a"])
    senkou_b = _last(ind["senkou_b"])

    # 遠藤洋上升模式：Close > MA25 且 MA25 > 20 日前的 MA25
    endo_up = (
        close is not None and ma25 is not None and close > ma25
    ) and (ma25 is not None and ma25_ago is not None and ma25 > ma25_ago)

    # 茂爺爺日線三合一：站上雲帶 + MACD 柱 > 0 + RSI 40~70（或 <35 超賣反彈）
    cloud_above = (
        close is not None and senkou_a is not None and senkou_b is not None
        and close > senkou_a and close > senkou_b
    )
    macd_ok = macd_hist is not None and macd_hist > 0
    rsi_ok = rsi is not None and (40.0 <= rsi <= 70.0 or rsi < 35.0)
    fujimoto_count = int(cloud_above) + int(macd_ok) + int(rsi_ok)

    valuation = compute_moriguchi_valuation(rec["symbol"], info)

    # 出場防線：跌破 MA25 或跌破 Close - 2.0 × ATR14
    atr_defense = round2(close - STOCK_DEFENSE_ATR_MULT * atr) if close is not None and atr is not None else None
    broke = (close is not None and ma25 is not None and close < ma25) or (
        atr_defense is not None and close is not None and close < atr_defense
    )

    if broke:
        rec["signal"] = SIGNAL_STOCK_STOP
        rec["market_regime"] = "🔴 跌破防守"
    elif not endo_up:
        rec["signal"] = SIGNAL_STOCK_WATCH
        rec["market_regime"] = "⚪ 趨勢未立"
    elif fujimoto_count >= 3:
        rec["signal"] = SIGNAL_STOCK_BUY
        rec["market_regime"] = "🟢 遠藤洋上升模式"
    else:
        rec["signal"] = SIGNAL_STOCK_HOLD
        rec["market_regime"] = "🟢 遠藤洋上升模式"

    defense = None
    if ma25 is not None and atr_defense is not None:
        defense = max(ma25, atr_defense)
    elif atr_defense is not None:
        defense = atr_defense
    elif ma25 is not None:
        defense = ma25
    _order_levels(rec, atr, defense=defense)

    rec["endo_uptrend"] = bool(endo_up)
    rec["endo_25ma_status"] = "✅ 通過" if endo_up else "❌ 未通過"
    rec["fujimoto_3in1_count"] = fujimoto_count
    rec["fujimoto_3in1_status"] = (
        f"✅ 三合一達成 ({fujimoto_count}/3)"
        if fujimoto_count >= 3 else f"❌ 未達成 ({fujimoto_count}/3)"
    )
    rec["rule_of_40"] = valuation["rule_of_40"]
    rec["rule_of_40_pass"] = valuation["rule_of_40_pass"]
    rec["target_price_2"] = valuation["target_price_2"]
    rec["floor_price"] = valuation["floor_price"]
    rec["atr_defense_sl"] = atr_defense
    rec["ma25_stop"] = rec["ma25"]
    return rec





# ===== 單一標的分析入口 =====
def analyze(symbol, name):
    model = "Stocks"
    category = FINE_CATEGORY_OF_SYMBOL.get(symbol, model)
    df, source = load_market_data(symbol)
    if df is None or df.empty:
        return {
            "symbol": symbol, "name": name, "model": model,
            "model_label": MODEL_LABEL.get(model, model), "category": category,
            "price": None, "change_pct": None, "data_source": "Failed",
            "data_source_status": "Failed", "signal": "⚪ 資料不足・觀望",
            "market_regime": "⚪ 資料不足", "suggested_weight_pct": 0.0,
        }
    ind = compute_indicators(df)
    rec = _base_record(model, symbol, name, category, ind, source)
    info = load_fundamentals(symbol)
    rec = _analyze_stocks(rec, ind, info)
    return rec


# ===== 摘要與帳本 =====
def build_summary(records):
    signal_counts = {}
    model_counts = {}
    for r in records:
        signal_counts[r["signal"]] = signal_counts.get(r["signal"], 0) + 1
        model_counts[r["model"]] = model_counts.get(r["model"], 0) + 1
    return {
        "total_assets": len(records),
        "signal_counts": signal_counts,
        "model_counts": model_counts,
    }


def append_signal_ledger(records):
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    rows = []
    for r in records:
        rows.append({
            "date": today,
            "symbol": r["symbol"],
            "model": r["model"],
            "close_price": r.get("price"),
            "signal": r.get("signal"),
            "suggested_weight_pct": r.get("suggested_weight_pct"),
            "rule_of_40": r.get("rule_of_40"),
            "target_price_2": r.get("target_price_2"),
            "floor_price": r.get("floor_price"),
            "yield_spread": r.get("yield_spread"),
            "momentum_rank": r.get("momentum_rank"),
            "cta_vote_score": r.get("cta_vote_score"),
        })
    new_df = pd.DataFrame(rows, columns=LEDGER_COLUMNS)
    existing = None
    if os.path.exists(LEDGER_FILE):
        try:
            existing = pd.read_csv(LEDGER_FILE)
            if list(existing.columns) != LEDGER_COLUMNS:
                existing = None
        except Exception:
            existing = None
    if existing is not None and not existing.empty:
        combined = pd.concat([existing, new_df], ignore_index=True)
    else:
        combined = new_df
    combined = combined.drop_duplicates(subset=["date", "symbol"], keep="last")
    combined.to_csv(LEDGER_FILE, index=False, encoding="utf-8")


def build_ledger_summary():
    if not os.path.exists(LEDGER_FILE):
        return {"total_signals": 0}
    try:
        df = pd.read_csv(LEDGER_FILE)
        by_symbol = df["symbol"].value_counts().to_dict() if "symbol" in df.columns else {}
        return {"total_signals": int(len(df)), "by_symbol": {k: int(v) for k, v in by_symbol.items()}}
    except Exception:
        return {"total_signals": 0}


# ===== 主程式 =====
def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    os.makedirs(HISTORY_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print(f"=== 日系名家純本金波段選股引擎（聚焦版） === 離線模式={OFFLINE_MODE}")

    # 聚焦：僅分析日系三大名家波段策略標的（個股 Stocks）
    records = []
    for symbol, name in ASSET_UNIVERSE["Stocks"].items():
        rec = analyze(symbol, name)
        records.append(rec)

    assets = {"Stocks": [r for r in records if r["model"] == "Stocks"]}

    live_count = sum(1 for r in records if r.get("data_source_status") == "Live")
    fallback_count = sum(1 for r in records if r.get("data_source_status") == "Cached")
    failed = [r["symbol"] for r in records if r.get("data_source_status") == "Failed"]

    output = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds"),
        "summary": build_summary(records),
        "ledger_summary": build_ledger_summary(),
        "system_health": {
            "live_count": live_count,
            "fallback_count": fallback_count,
            "failed_symbols": failed,
            "degraded": bool(failed),
        },
        "assets": assets,
    }

    for path in (OUTPUT_FILE, ROOT_OUTPUT_FILE):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)

    append_signal_ledger(records)

    print(f"✅ 已輸出 {OUTPUT_FILE} 與 {ROOT_OUTPUT_FILE}（{len(records)} 檔標的）")
    print(f"   訊號分布：{output['summary']['signal_counts']}")
    if failed:
        print(f"   ⚠️ 抓取失敗：{failed}")


if __name__ == "__main__":
    main()

