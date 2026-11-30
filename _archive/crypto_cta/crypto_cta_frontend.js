// 加密 CTA 前端渲染模組（封存自 index.html，完整可運行副本）
// 依賴全域：DATA（latest_signals.json）、CAPITAL（頂部本金輸入框）、cell()/num()/esc()/sigClass() 工具
// 用法：在既有工作台 HTML 中呼叫 renderCrypto() 即渲染「加密 CTA」分頁。
(function () {
  "use strict";

  // 幣圈現貨 stepSize 精度表（Binance LOT_SIZE）
  var STEP = { "BTC-USD": 0.00001, "ETH-USD": 0.0001, "SOL-USD": 0.01 };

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

  // Binance 純現貨買入顆數（stepSize 精度）
  function binanceQty(r) {
    if (!r || r.price == null || r.suggested_weight_pct == null || r.suggested_weight_pct <= 0) {
      return '<span class="v amber">⏸️ 不新建買單</span>';
    }
    var alloc = CAPITAL * (r.suggested_weight_pct / 100) * 0.98;
    var step = STEP[r.symbol] || 0.00001;
    var qty = Math.floor((alloc / r.price) / step) * step;
    var dec = step < 0.001 ? 5 : (step < 0.01 ? 4 : 2);
    return '<span class="v green">' + qty.toFixed(dec) + " 顆（stepSize " + step + "）</span>";
  }

  function renderCrypto() {
    var list = (DATA && DATA.assets && DATA.assets.Crypto) || [];
    var html = '<div class="cards">';
    list.forEach(function (r) {
      html += '<div class="card"><div class="head">'
        + '<span class="sym">' + esc(r.symbol) + '</span>'
        + '<span class="nm">' + esc(r.name) + '</span>'
        + '<span class="sig ' + sigClass(r.signal) + '">' + esc(r.signal) + "</span></div>";
      html += '<div class="grid">'
        + cell("現價", num(r.price, 2))
        + cell("日線 MA60 牛熊濾網", r.d1_ma60_filter || "N/A", (r.d1_ma60_filter || "").indexOf("🟢") === 0 ? "green" : "red")
        + cell("CTA 六策投票", r.cta_vote_score || "N/A", (r.cta_vote_long >= 4) ? "green" : "amber")
        + cell("20 日突破價", num(r.cta_breakout_price_20d, 2))
        + cell("4H+1D 共振", r.mtf_4h_1d_resonance || "N/A", (r.mtf_4h_1d_resonance || "").indexOf("✅") === 0 ? "green" : "amber")
        + cell("Taker 買盤比", (r.taker_buy_ratio_5d == null ? "N/A" : num(r.taker_buy_ratio_5d, 1) + "%"), (r.taker_buy_ratio_5d > 50) ? "green" : "amber")
        + cell("2.5x ATR 吊燈停損價", num(r.chandelier_stop, 2), "red")
        + cell("Binance 純現貨買入顆數", binanceQty(r))
        + "</div></div>";
    });
    html += "</div>";
    document.getElementById("content").innerHTML = html;
  }

  window.renderCrypto = renderCrypto;
})();
