## quant-multi-asset-engine 決策紀錄 (decision_log)
1. [紅線] Discord Webhook 與 API Keys 必須透過環境變數或 GitHub Secrets 讀取，嚴禁明文寫入 Git。
2. [紅線] 數據抓取必須具備容錯重試機制，防止單一資產報價異常導致 GitHub Actions 全域排程中斷。
3. [紅線] 無損重構：多餘模組（Crypto/Income/Macro/執行橋接器）一律「封存」而非刪除，主站聚焦日系名家個股波段；原碼快照保留於 _archive/。
4. [架構] quant_engine.py 精簡化：Crypto/Income/Macro 與 CTA/雙動能/建議倉位等未呼叫函數已自主引擎移除，完整原碼保留於 _archive/quant_engine.full_original.py；config.py 不動。
5. [紅線] GitHub Actions 會自動推送資料更新（chore: auto-update），push 前先 git pull --rebase；自動生成檔（latest_signals.json / signal_ledger.csv）衝突時以遠端最新資料為準。