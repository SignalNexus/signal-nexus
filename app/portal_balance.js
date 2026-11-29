(function () {
  const data = JSON.parse(document.getElementById("sb-data").textContent);
  const copy = data.copy;
  const mount = document.getElementById("sb-mount");
  const state = { dd: "protected", sort: "vol", venue: null, side: "all", search: "" };
  let keepSearch = false;

  function money(value, signed) {
    if (value === null || value === undefined || Number.isNaN(value)) return "—";
    const abs = Math.abs(value);
    const body = abs >= 1000
      ? "$" + abs.toLocaleString("en-US", { maximumFractionDigits: 0 })
      : "$" + abs.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (signed) return value >= 0 ? "+" + body : "-" + body;
    return value < 0 ? "-" + body : body;
  }

  function ddOf(row) {
    return state.dd === "protected" ? row.protectedDd : row.rawDd;
  }

  function sum(rows) {
    let vol = 0, longVol = 0, shortVol = 0, pnl = 0, dd = 0, missing = 0;
    rows.forEach(function (row) {
      if (row.vol !== null) {
        vol += row.vol;
        if (row.side === "long") longVol += row.vol;
        if (row.side === "short") shortVol += row.vol;
      }
      if (row.pnl !== null) pnl += row.pnl;
      const draw = ddOf(row);
      if (row.sumsDd && draw !== null) dd += draw;
      if (!row.hasBt) missing += 1;
    });
    return { vol: vol, longVol: longVol, shortVol: shortVol, pnl: pnl, dd: dd, missing: missing, count: rows.length };
  }

  function venues(rows) {
    const map = {};
    rows.forEach(function (row) {
      const item = map[row.venue] || (map[row.venue] = { venue: row.venue, label: row.label, longVol: 0, shortVol: 0, vol: 0, pnl: 0, dd: 0, count: 0, capital: capitalOf(row.venue) });
      if (row.vol !== null) {
        item.vol += row.vol;
        if (row.side === "long") item.longVol += row.vol;
        if (row.side === "short") item.shortVol += row.vol;
      }
      if (row.pnl !== null) item.pnl += row.pnl;
      const draw = ddOf(row);
      if (row.sumsDd && draw !== null) item.dd += draw;
      item.count += 1;
      item.eff = item.dd > 0 ? item.vol / item.dd : 0;
    });
    const list = Object.keys(map).map(function (key) { return map[key]; });
    const key = state.sort === "pnl" ? "pnl" : state.sort === "dd" ? "dd" : state.sort === "eff" ? "eff" : "vol";
    list.sort(function (a, b) { return b[key] - a[key]; });
    return list;
  }

  function visible(rows) {
    const query = state.search.trim().toLowerCase();
    return rows.filter(function (row) {
      if (state.venue && row.venue !== state.venue) return false;
      if (state.side !== "all" && row.side !== state.side) return false;
      if (!query) return true;
      return row.id.toLowerCase().indexOf(query) >= 0 || row.symbol.toLowerCase().indexOf(query) >= 0 || row.label.toLowerCase().indexOf(query) >= 0;
    }).sort(function (a, b) { return sortValue(b) - sortValue(a); });
  }

  function capitalOf(venue) {
    const amount = data.capital ? data.capital[venue] : null;
    return amount == null ? null : Number(amount);
  }

  function roi(pnl, capital) {
    if (pnl === null || capital === null || capital === undefined || capital <= 0) return null;
    return (pnl / capital) * 100;
  }

  function pct(value) {
    if (value === null || value === undefined || Number.isNaN(value)) return "—";
    const body = Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + "%";
    return value > 0 ? "+" + body : value < 0 ? "-" + body : body;
  }

  function esc(value) {
    return String(value).replace(/[&<>"]/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch];
    });
  }

  function draw() {
    const rows = data.rows;
    const total = sum(rows);
    const books = venues(rows);
    const shown = visible(rows);
    const ranks = efficiencyRanks(rows);
    const bookCapital = books.reduce(function (sum, book) { return sum + (book.capital || 0); }, 0);
    const bookRoi = roi(total.pnl, bookCapital);
    const longPct = total.vol > 0 ? (total.longVol / total.vol) * 100 : 50;
    const shortPct = total.vol > 0 ? (total.shortVol / total.vol) * 100 : 50;
    const maxSide = Math.max(1, ...books.map(function (book) { return Math.max(book.longVol, book.shortVol); }));
    const ddLabel = state.dd === "protected" ? copy.protected : copy.raw;
    mount.innerHTML =
      '<div class="sb-seg" data-dd><button data-dd-mode="protected" class="' + (state.dd === "protected" ? "is-on" : "") + '">' + esc(copy.protected) + '</button><button data-dd-mode="raw" class="' + (state.dd === "raw" ? "is-raw" : "") + '">' + esc(copy.raw) + "</button></div>" +
      '<div class="sb-kpis">' +
        card("vol", copy.volume, '<span class="vol">' + money(total.vol) + "</span>", volumeFoot(total, bookCapital), true) +
        '<article class="sb-card sb-kpi"><header><span>' + esc(copy.balance) + '</span><span class="sb-ico mix">L/S</span></header>' +
          '<div class="sb-balance"><span>' + longPct.toFixed(0) + "% / " + shortPct.toFixed(0) + '%</span></div>' +
          '<div class="sb-track"><i class="long" style="width:' + longPct + '%"></i><i class="short" style="width:' + shortPct + '%"></i></div>' +
          '<div class="sb-split"><span class="up">L ' + money(total.longVol) + '</span><span>Net ' + money(total.longVol - total.shortVol, true) + '</span><span class="short">S ' + money(total.shortVol) + "</span></div></article>" +
        card("up", copy.pnl, '<span class="up">' + money(total.pnl, true) + "</span>", kpiFoot(bookRoi, total), true) +
        card("dd", copy.dd + " · " + ddLabel, '<span class="down">' + money(-total.dd) + "</span>", state.dd === "protected" ? copy.protectedHint : copy.rawHint) +
      "</div>" +
      '<section class="sb-card"><div class="sb-head"><div><h3>' + esc(copy.venues) + "</h3><p>" + esc(copy.venueHint) + "</p></div>" +
        '<div class="sb-seg" data-sort>' + esc(copy.sort) +
          sortButton("vol", copy.vol) + sortButton("pnl", "PnL") + sortButton("dd", "DD") + sortButton("eff", copy.eff) +
        "</div></div>" +
        '<div class="sb-table sb-venues"><table><thead><tr><th>' + esc(copy.venue) + '</th><th>Long · Short</th><th class="num">L / S</th><th class="num">Net</th><th class="num">' + esc(copy.capital) + '</th><th class="num">PnL/mo</th><th class="num">ROI/mo</th><th class="num">DD</th></tr></thead><tbody>' +
          books.map(function (book) { return venueRow(book, maxSide); }).join("") +
        "</tbody></table></div></section>" +
      '<section class="sb-card"><div class="sb-tools"><div class="sb-head"><h3>' + esc(copy.deployments) + "</h3>" +
        (state.venue ? '<button class="sb-chip" data-clear>' + esc(labelOf(state.venue)) + " ×</button>" : "") +
      '</div><div class="sb-seg" data-side>' +
        sideButton("all", copy.all) + sideButton("long", copy.long) + sideButton("short", copy.short) +
      '</div><input class="sb-search" data-search placeholder="' + esc(copy.search) + '" value="' + esc(state.search) + '"></div>' +
      '<div class="sb-table sb-deploy"><table><thead><tr><th>' + esc(copy.strategy) + "</th><th>" + esc(copy.venue) + "</th><th>" + esc(copy.side) + '</th><th class="num">' + esc(copy.size) + '</th><th class="num">' + esc(copy.lev) + '</th><th class="num">' + esc(copy.cap) + '</th><th class="num">Vol/mo</th><th class="num">PnL/mo</th><th class="num">DD</th><th class="num">Vol/DD</th><th class="num">PnL/DD</th><th class="num">PnL/$10k</th><th class="num">DD/$100k</th><th class="num">#</th></tr></thead><tbody>' +
        (shown.length ? shown.map(function (row) { return deploymentRow(row, ranks); }).join("") : '<tr><td colspan="14">' + esc(copy.empty) + "</td></tr>") +
      "</tbody></table></div><p class=\"sb-note\" style=\"margin-top:12px\">" + esc(copy.note) + "</p></section>";
    bind();
  }

  function card(kind, title, value, note, html) {
    return '<article class="sb-card sb-kpi"><header><span>' + esc(title) + '</span><span class="sb-ico ' + kind + '">$</span></header><strong>' + value + "</strong><p>" + (html ? note : esc(note)) + "</p></article>";
  }

  function toneClass(value) {
    if (value > 0) return "up";
    if (value < 0) return "down";
    return "";
  }

  function kpiFoot(bookRoi, total) {
    const parts = [];
    if (bookRoi !== null) parts.push(esc(copy.roi) + ' <b class="sb-roi ' + toneClass(bookRoi) + '">' + pct(bookRoi) + "</b>");
    if (total.dd > 0) {
      const ratio = total.pnl / total.dd;
      parts.push(esc(copy.ret) + ' <b class="sb-ratio ' + toneClass(ratio) + '">' + ratio.toFixed(2) + "x</b>");
    }
    parts.push(esc(copy.noBt) + " " + total.missing);
    return parts.map(function (part, index) {
      return "<span>" + (index ? '<span class="sb-dot">· </span>' : "") + part + "</span>";
    }).join("");
  }

  function moneyNote(total) {
    return total.count + " " + copy.books;
  }

  function divide(num, den) {
    if (num === null || den === null || den === 0 || Number.isNaN(num) || Number.isNaN(den)) return null;
    return num / den;
  }

  function drawOf(row) {
    return row.sumsDd ? ddOf(row) : null;
  }

  function sortValue(row) {
    const draw = drawOf(row);
    if (state.sort === "pnl") return row.pnl || 0;
    if (state.sort === "dd") return draw || 0;
    if (state.sort === "eff") return divide(row.vol, draw) || 0;
    return row.vol || 0;
  }

  function efficiencyRanks(rows) {
    const ranked = rows.filter(function (row) { return divide(row.vol, drawOf(row)) !== null; });
    ranked.sort(function (a, b) { return divide(b.vol, drawOf(b)) - divide(a.vol, drawOf(a)); });
    const ranks = {};
    ranked.forEach(function (row, index) { ranks[row.id + "|" + row.venue] = index + 1; });
    return ranks;
  }

  function volumeFoot(total, capital) {
    const parts = [esc(moneyNote(total))];
    const perDd = divide(total.vol, total.dd);
    if (perDd !== null) parts.push("Vol/DD <b class=\"vol\">" + Math.round(perDd).toLocaleString("en-US") + "</b>");
    const perCapital = divide(total.vol, capital);
    if (perCapital !== null) parts.push(Math.round(perCapital).toLocaleString("en-US") + "× capital");
    const perMillion = divide(total.dd, total.vol);
    if (perMillion !== null) parts.push("DD <b class=\"down\">" + money(perMillion * 1000000) + "</b> / $1M");
    return parts.map(function (part, index) {
      return "<span>" + (index ? '<span class="sb-dot">· </span>' : "") + part + "</span>";
    }).join("");
  }

  function sortButton(id, label) {
    return '<button data-sort-key="' + id + '" class="' + (state.sort === id ? "is-on" : "") + '">' + esc(label) + "</button>";
  }

  function sideButton(id, label) {
    return '<button data-side-key="' + id + '" class="' + (state.side === id ? "is-on" : "") + '">' + esc(label) + "</button>";
  }

  function venueRow(book, maxSide) {
    const on = state.venue === book.venue;
    const longWidth = (book.longVol / maxSide) * 100;
    const shortWidth = (book.shortVol / maxSide) * 100;
    const longPct = book.vol > 0 ? Math.round((book.longVol / book.vol) * 100) : 0;
    const net = book.longVol - book.shortVol;
    const rate = roi(book.pnl, book.capital);
    return '<tr data-venue="' + esc(book.venue) + '" class="' + (on ? "is-on" : "") + '"><td>' + esc(book.label) + ' <span class="sb-note">(' + book.count + ")</span></td><td><div class=\"sb-bars\"><span class=\"long\">" +
      (book.longVol > 0 ? '<em class="up">' + money(book.longVol) + "</em>" : "") + '<b class="long" style="width:' + longWidth + '%"></b></span><span class="short"><b class="short" style="width:' + shortWidth + '%"></b>' +
      (book.shortVol > 0 ? '<em class="short">' + money(book.shortVol) + "</em>" : "") + "</span></div></td><td class=\"num\">" + longPct + "% / " + (book.vol > 0 ? 100 - longPct : 0) + '%</td><td class="num ' + toneClass(net) + '">' + money(net, true) + '</td><td class="num">' + money(book.capital) + '</td><td class="num up">' + money(book.pnl, true) + '</td><td class="num roi ' + toneClass(rate) + '">' + pct(rate) + '</td><td class="num down">' + money(-book.dd) + "</td></tr>";
  }

  function deploymentRow(row, ranks) {
    const draw = drawOf(row);
    const perDd = divide(row.vol, draw);
    const pnlDd = divide(row.pnl, draw);
    const pnlVol = divide(row.pnl, row.vol);
    const ddVol = divide(draw, row.vol);
    const tags = (!row.hasBt ? '<span class="sb-tag miss">' + esc(copy.noBt) + "</span>" : "") + (row.ddBasis === "profit_width" ? '<span class="sb-tag pw">PW</span>' : "");
    const rank = ranks[row.id + "|" + row.venue];
    return "<tr><td>" + esc(row.id) + tags + "</td><td>" + esc(row.label) + '</td><td><span class="sb-side ' + row.side + '">' + esc(row.side) + '</span></td><td class="num">' + money(row.size) + '</td><td class="num">' + row.leverage + 'x</td><td class="num vol">' + money(-row.cap) + '</td><td class="num">' + money(row.vol) + '</td><td class="num up">' + money(row.pnl, true) + '</td><td class="num down">' + (draw === null ? "—" : money(-draw)) + '</td><td class="num vol">' + (perDd === null ? "—" : Math.round(perDd).toLocaleString("en-US")) + '</td><td class="num ' + toneClass(pnlDd) + '">' + (pnlDd === null ? "—" : pnlDd.toFixed(2) + "x") + '</td><td class="num">' + (pnlVol === null ? "—" : money(pnlVol * 10000, true)) + '</td><td class="num">' + (ddVol === null ? "—" : money(ddVol * 100000)) + '</td><td class="num">' + (rank ? rank : "—") + "</td></tr>";
  }

  function labelOf(venue) {
    const row = data.rows.find(function (item) { return item.venue === venue; });
    return row ? row.label : venue;
  }

  function bind() {
    mount.querySelectorAll("[data-dd-mode]").forEach(function (button) {
      button.addEventListener("click", function () { state.dd = button.getAttribute("data-dd-mode"); draw(); });
    });
    mount.querySelectorAll("[data-sort-key]").forEach(function (button) {
      button.addEventListener("click", function () { state.sort = button.getAttribute("data-sort-key"); draw(); });
    });
    mount.querySelectorAll("[data-side-key]").forEach(function (button) {
      button.addEventListener("click", function () { state.side = button.getAttribute("data-side-key"); draw(); });
    });
    mount.querySelectorAll("[data-venue]").forEach(function (row) {
      row.addEventListener("click", function () {
        const venue = row.getAttribute("data-venue");
        state.venue = state.venue === venue ? null : venue;
        draw();
      });
    });
    const clear = mount.querySelector("[data-clear]");
    if (clear) clear.addEventListener("click", function () { state.venue = null; draw(); });
    const search = mount.querySelector("[data-search]");
    if (search) {
      search.addEventListener("input", function () {
        state.search = search.value;
        keepSearch = true;
        draw();
      });
      if (keepSearch) {
        search.focus();
        const end = search.value.length;
        search.setSelectionRange(end, end);
        keepSearch = false;
      }
    }
  }

  draw();
})();
