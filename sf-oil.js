/* sf-oil.js — 오피넷 국제유가·석유제품 공통 (113)
 * 데이터: VM이 화~토 18:20·21:20(129) 오피넷에서 받아 Oracle OIL_INTL_PRICES에 쌓음(하루 늦게 올라옴, fetch_opinet_oil.py).
 *   오피넷 약관(복제·유통·제3자 이용 금지) 때문에 공개 JSON 없음 → 관리자 로그인 API /api/oil-intl 로만 읽음.
 * 쓰는 곳: /dashboard/ ⛽ 국제유가 탭(#oil, 113에서 옛 /indicators/를 합침), 🔒 /stock-tools/kal/ (항공유·두바이 추세),
 *         /today/ 지수 칸 두바이·항공유 카드(129, 로그인일 때만)
 *
 *   sfOilLoad(cb, days, fresh)  fresh=true면 이 페이지 캐시를 안 쓰고 다시 읽음(129 /today/처럼 켜 두는 페이지용). 로그인을 최대 15초 기다린 뒤 일별 자료를 읽어 cb(rows) / 못 읽으면 cb(null, 이유)
 *                        이유: 'login'(로그인 안 함) · 'http'(API 오류) · 'empty'(자료 없음)
 *                        rows = 날짜 오름차순 [{price_date, dubai, brent, wti, kero(=항공유, 싱가포르 등유),
 *                                gas92, gas95, diesel001, diesel005, hsfo, naphtha, spread(=kero−dubai)}]
 *                        0·음수는 휴장·결측이라 null로 바꿈(107 규칙: 0을 값으로 쓰지 않음)
 *   sfOilAvg(rows, mode, keys)  mode 'm'(월) / 'q'(분기) → 위가 최근, [{k, n, ongoing, partial, 키별 평균, end:{키: 그 기간 마지막 값}, endDate}]
 *                        평균은 값 있는 날만의 단순 평균. 맨 위 기간이 아직 안 끝났으면 ongoing=true,
 *                        맨 아래 기간이 자료 시작 때문에 앞이 잘렸으면 partial=true (155)
 *   sfPeriodAvg(rows, mode, keys, dateKey)  위와 같은 계산을 날짜 칸 이름만 바꿔 씀(기본 'price_date') — 환율 등 다른 일별 자료도 (155)
 *   sfFxUsd(cb, days)    원달러 매매기준율(수출입은행, 공개 API /api/rates/exchange) 일별 → cb(rows) / 못 읽으면 cb(null)
 *                        rows = 날짜 오름차순 [{price_date, usd}] — /stock-tools/kal/ 월·분기 평균 표 환율 칸 (155)
 *   쓰는 곳 더: /rates/ 환율 표 월평균·분기평균 (sfPeriodAvg, 155)
 */
(function () {
  var API = 'https://swingfarmer.duckdns.org/api/oil-intl';
  var COLS = ['dubai', 'brent', 'wti', 'kero', 'gas92', 'gas95', 'diesel001', 'diesel005', 'hsfo', 'naphtha'];
  var cache = {};

  function clean(data) {
    return (data || []).map(function (r) {
      var o = { price_date: r.price_date };
      COLS.forEach(function (k) { var v = +r[k]; o[k] = (r[k] != null && v > 0) ? v : null; });
      o.spread = (o.kero != null && o.dubai != null) ? Math.round((o.kero - o.dubai) * 100) / 100 : null;
      return o;
    }).filter(function (o) { return COLS.some(function (k) { return o[k] != null; }); });
  }

  window.sfOilLoad = function (cb, days, fresh) {
    days = days || 1100;
    if (cache[days] && !fresh) return cb(cache[days]);
    (function wait(tries) {
      var u = window._sfAuth && window._sfAuth.currentUser;
      if (!u) { if (tries < 30) return setTimeout(function () { wait(tries + 1); }, 500); return cb(null, 'login'); }
      u.getIdToken().then(function (t) {
        return fetch(API + '?days=' + days, { headers: { Authorization: 'Bearer ' + t } });
      }).then(function (r) { return r.ok ? r.json() : Promise.reject('http'); })
        .then(function (d) {
          var rows = clean(d && d.data);
          if (!rows.length) return cb(null, 'empty');
          cache[days] = rows; cb(rows);
        }).catch(function () { cb(null, 'http'); });
    })(0);
  };

  window.sfPeriodAvg = function (rows, mode, keys, dateKey) {
    dateKey = dateKey || 'price_date';
    keys = keys || COLS.concat(['spread']);
    var key = function (r) {
      var d = r[dateKey], y = d.slice(0, 4), m = +d.slice(5, 7);
      return mode === 'q' ? y + ' ' + Math.ceil(m / 3) + 'Q' : y + '-' + String(m).padStart(2, '0');
    };
    var G = {};
    rows = rows.slice().sort(function (x, y) { return x[dateKey] < y[dateKey] ? -1 : x[dateKey] > y[dateKey] ? 1 : 0; });   // 날짜 오름차순으로 (기말 = 마지막 값)
    rows.forEach(function (r) {
      var k = key(r), g = G[k] || (G[k] = { k: k, n: 0, v: {}, end: {}, endDate: null });
      g.n++;
      keys.forEach(function (c) { if (r[c] != null) { (g.v[c] = g.v[c] || []).push(r[c]); g.end[c] = r[c]; } });
      if (!g.endDate || r[dateKey] > g.endDate) g.endDate = r[dateKey];
    });
    var out = Object.keys(G).sort().reverse().map(function (k) {
      var g = G[k], o = { k: k, n: g.n, end: g.end, endDate: g.endDate };
      keys.forEach(function (c) { var a = g.v[c]; o[c] = a && a.length ? a.reduce(function (x, y) { return x + y; }, 0) / a.length : null; });
      return o;
    });
    if (out.length && rows.length) {
      var ds = rows.map(function (r) { return r[dateKey]; }).sort();
      // 맨 위 기간이 아직 안 끝났으면 표시 (마지막 자료일 기준)
      var L = ds[ds.length - 1], mm = +L.slice(5, 7), endM = mode === 'q' ? Math.ceil(mm / 3) * 3 : mm;
      var lastDay = new Date(+L.slice(0, 4), endM, 0).getDate();
      if (endM !== mm || +L.slice(8, 10) < lastDay - 3) out[0].ongoing = true;
      // 맨 아래 기간이 자료 시작 때문에 앞이 잘렸으면 표시 (155)
      var F = ds[0], fm = +F.slice(5, 7), stM = mode === 'q' ? Math.floor((fm - 1) / 3) * 3 + 1 : fm;
      if (out.length > 1 && (stM !== fm || +F.slice(8, 10) > 6)) out[out.length - 1].partial = true;
    }
    return out;
  };
  window.sfOilAvg = function (rows, mode, keys) { return window.sfPeriodAvg(rows, mode, keys, 'price_date'); };

  var fxCache = {};
  window.sfFxUsd = function (cb, days) {
    days = days || 1200;
    if (fxCache[days]) return cb(fxCache[days]);
    fetch('https://swingfarmer.duckdns.org/api/rates/exchange?cur=USD&days=' + days)
      .then(function (r) { return r.ok ? r.json() : Promise.reject('http'); })
      .then(function (d) {
        var rows = ((d && d.data) || []).map(function (r) {
          var v = +(r.deal_bas_r || r.kftc_deal_bas_r); return { price_date: r.rate_date, usd: v > 0 ? v : null };
        }).filter(function (r) { return r.usd != null; }).sort(function (a, b) { return a.price_date < b.price_date ? -1 : 1; });
        if (!rows.length) return cb(null);
        fxCache[days] = rows; cb(rows);
      }).catch(function () { cb(null); });
  };
})();
