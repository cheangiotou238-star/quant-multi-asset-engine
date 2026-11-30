// 收息與債券前端渲染模組（封存自 index.html，完整可運行副本）
// 依賴全域：DATA（latest_signals.json）、CAPITAL（頂部本金輸入框）
// 用法：在既有工作台 HTML 中呼叫 renderIncome() 即渲染「收息與債券」分頁。
(function () {
  "use strict";

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function num(v, d) {
    if (v == null || isNaN(v)) return "N/A";
    return Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function sigClass(s) {
    if (!s) return "";
    if (s.indexOf("🟢") === 0) return "buy";
    if (s.indexOf("🔵") === 0) return "hold";
    if (s.indexOf("🔴") === 0) return "stop";
    return "def";
  }
  function cell(k, v, cls) {
    return '<div class="cell"><div class="k">' + esc(k) + '</div><div class="v ' + (cls || "") + '">' + v + "</div></div>";
  }

  // IBKR 純本金整數股建議（含港股每手 100 股）
  function ibkrShares(r) {
    if (!r || r.price == null || r.suggested_weight_pct == null || r.suggested_weight_pct <= 0) {
      return '<span class="v amber">⏸️ 不新建買單</span>';
    }
    var alloc = CAPITAL * (r.suggested_weight_pct / 100);
    if (r.symbol.indexOf(".HK") >= 0) {
      var lot = 100;
      var hk = Math.floor(alloc / r.price / lot) * lot;
      return '<span class="v green">' + num(hk, 0) + " 股（每手 100）</span>";
    }
    var shares = Math.floor(alloc / r.price);
    return '<span class="v green">' + num(shares, 0) + " 股</span>";
  }

  function renderIncome() {
    var list = (DATA && DATA.assets && DATA.assets.Income) || [];
    var html = '<div class="cards">';
    list.forEach(function (r) {
      var spread = (r.yield_spread == null ? "N/A" : (r.yield_spread >= 0 ? "+" : "") + num(r.yield_spread, 2) + "%");
      html += '<div class="card"><div class="head">'
        + '<span class="sym">' + esc(r.symbol) + '</span>'
        + '<span class="nm">' + esc(r.name) + '</span>'
        + '<span class="sig ' + sigClass(r.signal) + '">' + esc(r.signal) + "</span></div>";
      html += '<div class="grid">'
        + cell("現價", num(r.price, 2))
        + cell("股息殖利率", (r.dividend_yield_pct == null ? "N/A" : num(r.dividend_yield_pct, 2) + "%"))
        + cell("對比 10Y 美債利差", spread, (r.yield_spread != null && r.yield_spread > 0) ? "green" : "amber")
        + cell("MA200 年線多空", r.ma200_position || "N/A", (r.ma200_position || "").indexOf("🟢") === 0 ? "green" : "red")
        + cell("防守止損價", num(r.current_defense_sl, 2), "red")
        + cell("IBKR 純本金買入股數/手數", ibkrShares(r))
        + "</div></div>";
    });
    html += "</div>";
    document.getElementById("content").innerHTML = html;
  }

  window.renderIncome = renderIncome;
})();
