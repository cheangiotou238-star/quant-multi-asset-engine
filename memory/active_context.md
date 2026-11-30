## quant-multi-asset-engine 目前進行狀態 (active_context)
- 主網站已重塑為《日系名家純本金波段選股工作台》：聚焦日系三大名家波段策略（遠藤洋 25MA 上升趨勢、茂爺爺日線三合一、森口亮 40% 法則與目標價②）+ ATR 防守止損價。
- 頂部「實盤總本金 (USD)」與純本金風控閘門（單一標的 ≤20%、財報前 3 天禁買窗、整數股試算）已保留並強化。
- Crypto CTA／REITs & Bonds／雙動能／執行橋接器已無損封存至 _archive/（crypto_cta、reits_bonds、dual_momentum、execution_bridges），詳見 _archive/ARCHIVE_MANIFEST.md。
- quant_engine.py 已精簡：移除未呼叫的 Crypto/Income/Macro 函數（含 CTA/巨觀/雙動能/建議倉位與其常數、訊號），只保留個股 Stocks 波段邏輯；config.py 維持原狀。
- 原完整快照 _archive/quant_engine.full_original.py 與 _archive/index.full_original.html。
- 前端 index.html 與 public/index.html 保持一字不差同步。
