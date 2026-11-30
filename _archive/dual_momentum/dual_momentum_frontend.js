// 雙動能配置前端渲染模組（封存自 index.html，完整可運行副本）
// 依賴全域：DATA（latest_signals.json，含 macro_overview 與 sgov_parking_pct）、CAPITAL
// 用法：在既有工作台 HTML 中呼叫 renderMacro() 即渲染「雙動能配置與現金池」分頁。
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
  function pct(v, d) {
    if (v == null || isNaN(v)) return "N/A";
    return (v >= 0 ? "+" : "") + Number(v).toFixed(d == null ? 2 : d) + "%";
  }

  function ibkrShares(r) {
    if (!r || r.price == null || r.suggested_weight_pct == null || r.suggested_weight_pct <= 0) {
      return '<span class="v amber">⏸️ 不新建買單</span>';
    }
    var alloc = CAPITAL * (r.suggested_weight_pct / 100);
    var shares = Math.floor(alloc / r.price);
    return '<span class="v green">' + num(shares, 0) + " 股</span>";
  }

  function renderMacro() {
    var list = (DATA && DATA.assets && DATA.assets.Macro) || [];
    var m = (DATA && DATA.macro_overview) || {};
    var park = DATA ? DATA.sgov_parking_pct : null;
    var html = "";
    html += '<div class="banner">'
      + '<div class="lbl">🏦 SGOV 美元現金池當前建議停泊比例</div>'
      + '<div class="big">' + (park == null ? "N/A" : num(park, 2) + "%") + "</div>"
      + '<div class="macro-grid">'
      + '<div class="macro-item"><div class="k">10Y 美債殖利率</div><div class="v">' + (m.us10y_yield == null ? "N/A" : num(m.us10y_yield, 3) + "%") + "</div></div>"
      + '<div class="macro-item"><div class="k">美元指數 DXY</div><div class="v">' + num(m.dxy, 2) + "</div></div>"
      + '<div class="macro-item"><div class="k">VIX 恐慌指數</div><div class="v">' + num(m.vix, 2) + " (" + (m.vix_zone || "N/A") + ")</div></div>"
      + '<div class="macro-item"><div class="k">幣圈恐慌貪婪</div><div class="v">' + (m.crypto_fear_greed == null ? "N/A" : num(m.crypto_fear_greed, 0) + " (" + (m.crypto_fear_greed_classification || "N/A") + ")") + "</div></div>"
      + "</div></div>";

    html += "<table><thead><tr>"
      + "<th>標的</th><th>現價</th><th>MA200 絕對動能</th><th>6 個月相對 SGOV 超額報酬</th><th>動能排名 Rank</th><th>建議配置權重 %</th><th>IBKR 委託單試算</th>"
      + "</tr></thead><tbody>";
    list.forEach(function (r) {
      var abs = r.above_ma200 ? '<span class="v green">站上</span>' : '<span class="v red">跌破</span>';
      html += "<tr>"
        + "<td><b>" + esc(r.symbol) + "</b> " + esc(r.name) + "</td>"
        + '<td class="num">' + num(r.price, 2) + "</td>"
        + "<td>" + abs + "</td>"
        + '<td class="num">' + (r.excess_return_vs_sgov == null ? "N/A" : pct(r.excess_return_vs_sgov)) + "</td>"
        + '<td class="num">' + (r.momentum_rank == null ? "—" : r.momentum_rank) + "</td>"
        + '<td class="num">' + (r.suggested_weight_pct == null ? "0" : num(r.suggested_weight_pct, 2) + "%") + "</td>"
        + "<td>" + ibkrShares(r) + "</td>"
        + "</tr>";
    });
    html += "</tbody></table>";
    document.getElementById("content").innerHTML = html;
  }

  window.renderMacro = renderMacro;
})();
