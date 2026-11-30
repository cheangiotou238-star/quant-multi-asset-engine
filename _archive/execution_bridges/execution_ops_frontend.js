// 實盤操作與下單指令說明分頁（封存自 index.html renderOps()，完整可運行副本）
// 依賴全域：DATA（latest_signals.json，含 ledger_summary）
// 用法：在既有工作台 HTML 中呼叫 renderOps() 即渲染「實盤操作與下單指令」分頁。
(function () {
  "use strict";

  function num(v, d) {
    if (v == null || isNaN(v)) return "N/A";
    return Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function renderOps() {
    var ls = (DATA && DATA.ledger_summary) || {};
    var html = '<div class="ops">';
    html += '<div class="card"><h3>💰 本金試算器用法</h3><ul class="list">'
      + "<li>於頁面頂部輸入「實盤總本金 (USD)」，四個策略分頁的「IBKR 純本金整數股買入建議」與「Binance 純現貨買入顆數」會即時重算。</li>"
      + "<li>純本金鐵律：僅用已結算現金，單一標的 ≤ 20%，手續費 + 滑點計入買入總額，零槓桿、零借貸、零放空。</li>"
      + "</ul></div>";

    html += '<div class="card"><h3>🔒 IBKR / Binance 十大純本金安全閘門狀態</h3><ul class="list">'
      + "<li>① 品種攔截：Crypto/.TW 走 Binance，槓桿反向 ETN 禁買清單攔截</li>"
      + "<li>② 訊號過濾：僅「看多」主訊號才建新買單，跌破防守只平倉不追價</li>"
      + "<li>③ 同幣種現金鎖：已結算 SettledCash 檢核，禁止跨幣種自動借貸計息</li>"
      + "<li>④ 整數股 / 港股每手對齊：美股整數股、0823.HK 每手 100 股</li>"
      + "<li>⑤ 手續費蠶食攔截：雙邊最低手續費佔比 ≤ 0.50%</li>"
      + "<li>⑥ 單一標的 20% 防跳空上限</li>"
      + "<li>⑦ 財報前夕跳空禁買窗：財報前 3 天禁止新建波段買單</li>"
      + "<li>⑧ GTC 括號單原子綁定：限價買入 + 止損 + 停利三單綁定送出</li>"
      + "<li>⑨ 單次執行最多 5 組委託單（熔斷）＋每單間隔 1.5 秒</li>"
      + "<li>⑩ 異常持倉巡檢：負持倉 / 碎股 / 負現金凍結</li>"
      + "</ul></div>";

    html += '<div class="card"><h3>📒 歷史訊號帳本摘要（signal_ledger.csv）</h3><ul class="list">'
      + "<li>累計訊號筆數：" + num(ls.total_signals, 0) + "</li>"
      + "<li>以 date + symbol 去重，每日自動追記四大策略訊號、建議倉位、40% 法則、目標價②、利差與動能排名。</li>"
      + "</ul></div>";

    html += '<div class="card"><h3>⌨️ 一行式終端機下單指令</h3>'
      + '<div class="code">python -u quant_engine.py --offline'
      + "\n"
      + "python -u ibkr_bridge.py --dry-run"
      + "\n"
      + "python -u binance_spot_bridge.py --dry-run"
      + "\n"
      + "python notifier.py</div>"
      + "<p style=\"font-size:.8rem;color:var(--muted);margin-top:8px;\">實盤連線 IB Gateway / TWS 後，將 --dry-run 改為 --execute（ibkr_bridge.py）即送出 GTC 括號單。</p>"
      + "</div>";

    html += "</div>";
    document.getElementById("content").innerHTML = html;
  }

  window.renderOps = renderOps;
})();
