# crypto_cta 封存模組說明

## 內容
- `crypto_cta_engine.py`：加密貨幣 CTA 波段後端引擎（完整可運行副本）。
- `crypto_cta_frontend.js`：加密 CTA 前端渲染模組（完整可運行副本）。

## 封存來源
自 `quant_engine.py` 與 `index.html` 無損移出（原完整快照見 `_archive/quant_engine.full_original.py`）。

## 核心演算法
1. 日線 MA60 牛熊濾網：`Close > MA60` 才進入牛市多頭區。
2. CTA 六策投票 `compute_cta_vote()`：唐奇安 20 高低突破 / MA20 vs MA60 / MACD / RSI14 / Close vs MA20 / ADX 趨勢。
3. 4H + 1D 共振：4H Close > 4H MA20。
4. Taker 主動買盤比 `compute_taker_buy_ratio()`：近 5 日 Taker 買量 / 總量。
5. 2.5x ATR 吊燈停損：`chandelier = Highest_High_20d − 2.5 × ATR14`。

## 標的池
BTC-USD（BTCUSDT）、ETH-USD（ETHUSDT）、SOL-USD（SOLUSDT）。

## 依賴套件
pandas、numpy、requests（幣圈走 Binance API，不需 yfinance）。

## 快速重建獨立網站 / App
```python
from crypto_cta_engine import analyze_crypto
rec = analyze_crypto("BTC-USD")
```
前端直接掛載 `crypto_cta_frontend.js` 的 `window.renderCrypto`，並準備好全域 `DATA`（`latest_signals.json`）與 `CAPITAL`。
