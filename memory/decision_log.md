## quant-multi-asset-engine 決策紀錄 (decision_log)
1. [紅線] Discord Webhook 與 API Keys 必須透過環境變數或 GitHub Secrets 讀取，嚴禁明文寫入 Git。
2. [紅線] 數據抓取必須具備容錯重試機制，防止單一資產報價異常導致 GitHub Actions 全域排程中斷。
3. [紅線] 無損重構：多餘模組（Crypto/Income/Macro/執行橋接器）一律「封存」而非刪除，主站聚焦日系名家個股波段；原碼快照保留於 _archive/。