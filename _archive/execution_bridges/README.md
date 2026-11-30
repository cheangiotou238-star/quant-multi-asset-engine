# execution_bridges 封存模組說明

## 內容（自專案根目錄無損遷移，內容逐字保留）
- `ibkr_bridge.py`：IBKR 100% 純本金・零槓桿安全下單橋接器（10 道防坑閘門、GTC 括號單、`--dry-run`/`--check-account`/`--execute` 三模式）。
- `binance_spot_bridge.py`：Binance 純現貨橋接器（鎖死 `/api/v3` 現貨端點、時間同步 offset_ms、LOT_SIZE/stepSize/tickSize 精度校正）。
- `notifier.py`：Discord Webhook 訊號推播。
- `execution_ops_frontend.js`：實盤操作與下單指令說明分頁（封存自 `index.html renderOps()`）。

## 依賴套件
- `ibkr_bridge.py`：`ib_insync`（選用，未安裝時自動進入離線模擬模式）。
- `binance_spot_bridge.py`：`requests`。
- `notifier.py`：`requests`、`python-dotenv`。
- 三者皆依賴專案根目錄的 `config.py`（IBKR 連線與 10 道安全閘門常數、禁槓桿清單、離線預覽本金）與 `public/data/latest_signals.json`。

## 快速重建獨立網站 / App
從專案根目錄執行（路徑皆為相對路徑，以專案根目錄為工作目錄）：
```bash
python _archive/execution_bridges/ibkr_bridge.py --dry-run
python _archive/execution_bridges/binance_spot_bridge.py --dry-run
python _archive/execution_bridges/notifier.py
```
實盤連線 IB Gateway / TWS 後，將 `--dry-run` 改為 `--execute`（ibkr_bridge.py）即送出 GTC 括號單。

## 注意
遷移後 `config.py` 保留於專案根目錄（供封存橋接器與主引擎共用），故封存橋接器仍可正常 import `config`。
