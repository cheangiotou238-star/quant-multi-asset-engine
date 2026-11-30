# 封存區清單 ARCHIVE_MANIFEST

> 產生日期：2026-11-30
> 最高原則：**無損重構** — 所有封存模組皆為「完整可運行副本」，嚴禁刪除任何程式碼。
> 主網站已重塑為《日系名家純本金波段選股工作台》，聚焦日系三大名家波段策略（遠藤洋 25MA、茂爺爺日線三合一、森口亮 40% 法則與目標價②）與 ATR 防守止損價。

## 目錄總覽

| 子目錄 | 封存內容 |
|---|---|
| `crypto_cta/` | 加密貨幣 MA60、CTA 六策投票、2.5x ATR 吊燈停損、Binance 現貨試算 |
| `reits_bonds/` | VNQ / O / 0823.HK / TLT / IEF 殖利率與 10Y 美債利差 |
| `dual_momentum/` | VOO / QQQ / GLD / IAU / SGOV 雙動能與現金池配置 |
| `execution_bridges/` | 實盤操作說明分頁、`ibkr_bridge.py`、`binance_spot_bridge.py`、`notifier.py` |
| （根）`quant_engine.full_original.py` | 原引擎完整快照（993 行，重構前全量備份） |
| （根）`index.full_original.html` | 原前端完整快照（409 行，重構前全量備份） |

---

## 1. crypto_cta/

### 檔案路徑
- `_archive/crypto_cta/crypto_cta_engine.py`
- `_archive/crypto_cta/crypto_cta_frontend.js`
- `_archive/crypto_cta/README.md`

### 核心演算法公式
- MA60 牛熊濾網：`bull = Close > MA60`
- CTA 六策投票：唐奇安 20 高低突破／MA20 vs MA60／MACD 線／RSI14 > 50／Close vs MA20／ADX > 20 且 +DI > -DI → 多空票數 `cta_vote_score = "{long}/6 看多"`
- 4H+1D 共振：`h4_bull = Close(4H) > MA20(4H)`
- Taker 買盤比：`taker = Σ近5日 taker_base / Σ近5日 Volume × 100`
- 2.5x ATR 吊燈停損：`chandelier = Highest_High_20d − 2.5 × ATR14`

### 輸入參數格式
`analyze_crypto(symbol: str, name: str|None)`；`symbol ∈ {BTC-USD, ETH-USD, SOL-USD}`。

### 輸出數據結構
`dict`：symbol / name / model / category / price / change_pct / signal / market_regime / cta_vote_score / cta_vote_long / cta_vote_short / taker_buy_ratio_5d / chandelier_stop / breakout_entry_price / cta_breakout_price_20d / mtf_4h_1d_resonance / d1_ma60_filter / ma20 / ma60 / ma200 / rsi14 / atr14 / current_defense_sl / take_profit_price / trailing_stop_price。

### 依賴套件
pandas、numpy、requests。

---

## 2. reits_bonds/

### 檔案路徑
- `_archive/reits_bonds/reits_bonds_engine.py`
- `_archive/reits_bonds/reits_bonds_frontend.js`
- `_archive/reits_bonds/README.md`

### 核心演算法公式
- REITs 殖利率利差：`yield_spread = 股息殖利率(%) − 10Y 美債殖利率(%)`，利差 > 0 才收息買進。
- Bonds 利差：`yield_spread = 10Y 殖利率 − 10Y 殖利率 200 日均值`（乖離，點）。
- MA200 年線生命線：`Close > MA200` 站上年線；跌破年線暫停買進。
- 防守止損：站上年線以 `MA200` 為生命線；跌破年線以 `Close × 0.97` 緩衝。

### 輸入參數格式
`analyze_income(symbol: str, name: str|None, macro: dict|None)`；`symbol ∈ {VNQ, O, 0823.HK, TLT, IEF}`。

### 輸出數據結構
`dict`：symbol / name / model / category / price / signal / market_regime / dividend_yield_pct / yield_spread / yield_spread_label / ma200_position / current_defense_sl / take_profit_price / trailing_stop_price / ma200 / rsi14 / atr14。

### 依賴套件
pandas、numpy、requests、yfinance。

---

## 3. dual_momentum/

### 檔案路徑
- `_archive/dual_momentum/dual_momentum_engine.py`
- `_archive/dual_momentum/dual_momentum_frontend.js`
- `_archive/dual_momentum/README.md`

### 核心演算法公式
- 絕對動能 Faber 200MA：`above_ma200 = Close > MA200`
- 相對動能：`excess_return_vs_sgov = ret_6m_pct − SGOV ret_6m_pct`
- 雙動能過關：`abs_ok = above_ma200 and (ret_6m > SGOV ret_6m)`
- 動能排名：`momentum_score = (ret_63 + ret_126) / 2`，由高至低排名。
- 建議倉位：逆波動率風險平價 `inv_vol = 1 / max(vol20, 0.5)`，防禦訊號歸零移轉 SGOV。

### 輸入參數格式
`analyze_macro(symbol: str, name: str|None)`；`symbol ∈ {VOO, QQQ, GLD, IAU, SGOV}`。
`apply_dual_momentum(records: list[dict], sgov_ret_126: float|None)`、`assign_weights(records: list[dict])`。

### 輸出數據結構
`records` 回填：signal / market_regime / momentum_rank / excess_return_vs_sgov / above_ma200 / ma200_position / ret_3m_pct / ret_6m_pct / momentum_score / suggested_weight_pct / current_defense_sl。

### 依賴套件
pandas、numpy、requests、yfinance。

---

## 4. execution_bridges/

### 檔案路徑
- `_archive/execution_bridges/ibkr_bridge.py`（10 道防坑閘門 + GTC 括號單）
- `_archive/execution_bridges/binance_spot_bridge.py`（純現貨 `/api/v3` 鎖死 + 精度校正）
- `_archive/execution_bridges/notifier.py`（Discord Webhook 推播）
- `_archive/execution_bridges/execution_ops_frontend.js`（實盤操作說明分頁）
- `_archive/execution_bridges/README.md`

### 核心演算法公式
- IBKR 純本金整數股：`qty = floor(可用現金 / (限價 × 成本緩衝) / 每手) × 每手`；港股每手 100 股。
- 10 道閘門：品種攔截 → 訊號過濾 → 同幣種現金鎖 → 整數股/每手對齊 → 手續費蠶食（≤0.50%）→ 單一標的 20% 上限 → T+1 交割鎖 → GTC 括號單 → 財報禁買窗（3 天）→ 異常持倉巡檢。
- Binance 精度校正：`qty = floor(raw_qty / stepSize) × stepSize`（Decimal ROUND_DOWN）、`price = floor(price / tickSize) × tickSize`。

### 輸入參數格式
`ibkr_bridge.py --dry-run | --check-account | --execute [--cash-usd N] [--cash-hkd N] [--port N]`。
`binance_spot_bridge.py --dry-run | --sync-time [--cash-usd N]`。

### 輸出數據結構
`ibkr_order_plan.json`：generated_at / mode / cash_balances / config / summary / orders[]。
`binance_spot_plan.json`：generated_at / mode / spot_base / time_sync / cash_usd / orders[]。

### 依賴套件
ib_insync（選用）、requests、python-dotenv；並依賴專案根 `config.py` 與 `public/data/latest_signals.json`。

---

## 重建獨立網站 / App 指引

1. 從對應子目錄複製 `*_engine.py`（後端）與 `*_frontend.js`（前端）。
2. 準備 `latest_signals.json` 資料源（或直接呼叫 `analyze_*()` 入口）。
3. 前端掛載 `window.renderCrypto / renderIncome / renderMacro / renderOps`，並提供全域 `DATA` 與 `CAPITAL`。
4. 依賴套件見各子目錄 README 的「依賴套件」一節；`pip install -r requirements.txt` 即可涵蓋。
