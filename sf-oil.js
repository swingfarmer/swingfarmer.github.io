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
 *   <div data-sf-oil-timing></div>  두면 「두바이·항공유 값은 언제 나오나」 접힌 설명을 채움(155 — /dashboard/#oil, 🔒 /kal/). 글은 아래 TIMING 한 곳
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

  // (155) 두바이·항공유 값이 나오는 시각 — Platts 마감 시각은 S&P Global 기사로 확인, 오피넷 게시 시각은 우리 VM 감시 로그(11/25~28)
  var TIMING =
    '<details style="margin-top:10px;font-size:12px;line-height:1.7"><summary style="cursor:pointer;font-weight:600">🕔 두바이·항공유 값은 언제 나오나 (한국 시간)</summary>' +
    '<table style="border-collapse:collapse;width:100%;margin-top:6px">' +
    '<tr><th style="text-align:left;padding:4px 6px;border-bottom:1px solid rgba(128,128,128,.35)">단계</th><th style="text-align:left;padding:4px 6px;border-bottom:1px solid rgba(128,128,128,.35)">한국 시간</th><th style="text-align:left;padding:4px 6px;border-bottom:1px solid rgba(128,128,128,.35)">내용</th></tr>' +
    [['① 그날 값 확정', '당일 <b>17:30</b><br>(싱가포르 16:30)', '플래츠(Platts) 싱가포르 장 마감 평가(MOC) 시각 기준으로 그날 두바이·항공유(등유) 값이 정해짐. 새 호가 마감은 17:15(싱가포르 16:15)'],
     ['② 유료 단말기', '당일 저녁 (18:30~19:00쯤 — 미확인)', '블룸버그·플래츠 구독 기관(정유사·증권사·언론)'],
     ['③ 무료 공개 (오피넷)', '다음 날 <b>08:45~09:00</b>쯤', '한국석유공사 오피넷에 전날 값으로 올라옴(화~토). 우리 감시 기록: 11/25·26 08:46~09:00, 11/27·28 08:49'],
     ['④ 이 사이트', '③ 뒤 1분 안쪽', 'VM이 화~토 08:45~09:10 1분마다 오피넷을 보고(뒤로는 15분마다) 받자마자 DB → /today/·/dashboard/#oil·🔒 /kal/ (로그인일 때만) + 텔레그램 봇1']]
      .map(function (r) { return '<tr>' + r.map(function (c) { return '<td style="padding:4px 6px;border-bottom:1px solid rgba(128,128,128,.2);vertical-align:top;text-align:left;white-space:normal">' + c + '</td>'; }).join('') + '</tr>'; }).join('') +
    '</table><div style="margin-top:6px;opacity:.8">→ 국내 장중(09:00~15:30)에 무료로 볼 수 있는 건 <b>전날</b> 값까지. 그날 값은 17:30에 정해지지만 유료로만 보이고, 무료로는 다음 날 아침. ' +
    '싱가포르 공휴일(평일)엔 평가가 없어 값이 비어 있음(「-」). 금요일 값은 토요일 아침에 올라오고, 월요일 아침엔 새 값이 없음(월요일 값은 화요일 아침).</div></details>';
  function fillTiming() {
    var els = document.querySelectorAll('[data-sf-oil-timing]');
    for (var i = 0; i < els.length; i++) if (!els[i].innerHTML) els[i].innerHTML = TIMING;
  }
  if (typeof document === 'undefined') {} else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fillTiming); else fillTiming();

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
