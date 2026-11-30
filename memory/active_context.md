## quant-multi-asset-engine 目前進行狀態 (active_context)
- 主網站已重塑為《PlainStock Check》（白話買股體檢站）：英文為主四語切換（EN/繁中/日本語/PT-PT），100% 純本金零槓桿風控保留。
- 四大白話體檢卡：① 短期趨勢(現價 vs MA25) ② 動能(MA排列+RSI14+MACD) ③ 成長與合理價(Rule of 40 + EPS×PER目標價) ④ 止損與安全股數(2×ATR + 20%上限 + 最大損失)，每卡含白話說明、逐步算式與書目出處。
- 任意代號即時查詢：優先讀 data/latest_signals.json + data/history/*.csv（秒開 AAPL/NVDA/2330.TW）；新代號走 Yahoo Finance v8/finance/chart + CORS 代理多重備援（直連→corsproxy.io→allorigins→重試）。
- 新手範例標籤 AAPL / KO / NVDA / 2330.TW，進站預設 AAPL 直接顯示完整報告，無需等待。
- 已移除所有「日系名家/遠藤洋/茂爺爺/森口亮」標題代名詞；書目出處仍保留於每卡底部（遠藤洋/藤本茂/森口亮/Wilder）。
- 數據源說明卡（🔍）標明 Yahoo Finance 公開數據、報價延遲與資料時間戳記。
- 視覺維持象牙白 #F8F9F4 × 深炭灰 #232528；前端純 JS 零依賴，符合 Windows 11 (6GB RAM) 輕量化。
- index.html 與 public/index.html 保持逐位元組一致；quant_engine.py / config.py / data/* 未動。
