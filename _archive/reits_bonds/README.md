# reits_bonds 封存模組說明

## 內容
- `reits_bonds_engine.py`：收息信託與美債後端引擎（完整可運行副本）。
- `reits_bonds_frontend.js`：收息與債券前端渲染模組（完整可運行副本）。

## 封存來源
自 `quant_engine.py` 與 `index.html` 無損移出（原完整快照見 `_archive/quant_engine.full_original.py`）。

## 標的池
- REITs：VNQ、O、0823.HK（殖利率利差模型，無 EPS）。
- 美債：TLT、IEF（10Y 美債殖利率乖離模型）。

## 核心演算法
1. REITs 殖利率利差 = 股息殖利率(%) − 10Y 美債殖利率(%)，利差 > 0 才收息買進。
2. Bonds 利差 = 10Y 美債殖利率 − 其 200 日均值（乖離，點）。
3. MA200 年線生命線：`Close > MA200` 才站上年線；跌破年線暫停買進。
4. 防守止損：站上年線以 MA200 為生命線，跌破年線以 `Close × 0.97` 防守緩衝。

## 依賴套件
pandas、numpy、requests、yfinance。

## 快速重建獨立網站 / App
```python
from reits_bonds_engine import analyze_income, fetch_macro_overview
macro = fetch_macro_overview()
rec = analyze_income("VNQ", "美國房地產ETF (VNQ)", macro)
```
前端直接掛載 `reits_bonds_frontend.js` 的 `window.renderIncome`，並準備好全域 `DATA` 與 `CAPITAL`。
