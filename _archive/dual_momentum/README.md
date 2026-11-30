# dual_momentum 封存模組說明

## 內容
- `dual_momentum_engine.py`：雙動能配置後端引擎（完整可運行副本）。
- `dual_momentum_frontend.js`：雙動能配置與現金池前端渲染模組（完整可運行副本）。

## 封存來源
自 `quant_engine.py` 與 `index.html` 無損移出（原完整快照見 `_archive/quant_engine.full_original.py`）。

## 標的池
- 指數 ETF：VOO、QQQ。
- 黃金：GLD、IAU。
- 現金停泊池：SGOV（超短期國庫券 ETF）。

## 核心演算法
1. 絕對動能 Faber 200MA：`Close > MA200` 站上年線。
2. 相對動能：6 個月報酬 `ret_126` 與 SGOV 比較，超額報酬 = `ret_6m − SGOV ret_6m`。
3. 雙動能過關 `abs_ok`：站上 MA200 且跑贏 SGOV。
4. 動能排名：`momentum_score = (ret_63 + ret_126) / 2`，由高至低排名。
5. 建議倉位 `assign_weights()`：逆波動率風險平價（1/vol20），防禦訊號歸零移轉 SGOV。

## 依賴套件
pandas、numpy、requests、yfinance。

## 快速重建獨立網站 / App
```python
from dual_momentum_engine import analyze_macro, apply_dual_momentum, assign_weights
records = [analyze_macro(s) for s in ("VOO", "QQQ", "GLD", "IAU", "SGOV")]
sgov = next((r for r in records if r["symbol"] == "SGOV"), None)
apply_dual_momentum(records, sgov.get("ret_6m_pct") if sgov else None)
sgov_parking = assign_weights(records)
```
前端直接掛載 `dual_momentum_frontend.js` 的 `window.renderMacro`，並準備好全域 `DATA`（含 `macro_overview` 與 `sgov_parking_pct`）與 `CAPITAL`。
