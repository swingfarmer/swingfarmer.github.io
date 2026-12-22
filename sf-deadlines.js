/* ============================================================
   sf-deadlines.js v1 (172) — 저장해 둔 기록에서 「다가오는 날짜」 뽑기
   쓰는 곳: 🔒 /today/my/ 「⏰ 다가오는 날짜」, VM scripts/deadline_calc.js(→ deadline_alert.py 텔레그램)
   규칙은 여기 한 곳. 이름·날짜만 꺼내고 금액·수수료율·전화번호·계좌 끝자리·메모는 꺼내지 않음.
   node 12(VM)에서도 돌게 옛 문법만 씀(?. ?? 등 없음).

   sfDeadlines(docs, '2026-12-22')
     docs = { 'broker-fees':{slots:[{data,savedAt}]}, cardmanager:{…}, telecom_lines:{…} }  — 저장 칸 여러 개면 가장 최근에 저장한 것
     → { items:[{src,page,name,what,date,d,end}], saved:{키:savedAt} }   d = 남은 날, end = true면 「끝나기 전에 할 일」(7일 전·하루 전 알림), false면 「그날부터 됨」(당일 알림)
   날짜 칸을 더하려면 아래 READ에 한 줄.
   ============================================================ */
(function(root){
  var PAGES = {
    'broker-fees':   { n: '증권 수수료', page: '/stock-tools/broker-fees/', ls: 'sf_bf_state_v1' },
    'cardmanager':   { n: '카드',       page: '/card-manager/',            ls: 'sf_cardmanager_v2' },
    'telecom_lines': { n: '통신',       page: '/telecom/',                 ls: 'sf_telecom_lines' }
  };
  var CAR = { skt: 'SKT', kt: 'KT', lgu: 'LGU+', mvno: '알뜰폰' };
  function join(a){ return a.filter(function(x){ return x; }).join(' '); }
  function plusM(s, n){   // 개통월 포함 n+1개월차 1일 (통신 페이지 mPlus와 같음)
    var m = /^(\d{4})-(\d{2})-\d{2}$/.exec(s || ''); if (!m) return '';
    var k = +m[1] * 12 + (+m[2] - 1) + n; return Math.floor(k / 12) + '-' + ('0' + (k % 12 + 1)).slice(-2) + '-01';
  }
  var READ = {
    'broker-fees': function(d, add){ (d.accs || []).forEach(function(a){
      var n = (a.name || a.broker || '이름 없는 계좌') + (a.type && a.type !== '종합(위탁)' ? ' · ' + a.type : ''), kr = a.kr || {}, us = a.us || {};
      if (kr.mode !== 'normal') add(n, '국내 수수료 우대 끝', kr.end, true);
      add(n, '해외 우대 끝', us.end, true);
    }); },
    'cardmanager': function(d, add){ (d.cards || []).forEach(function(c){
      var n = join([c.issuer, c.cardName]) || '이름 없는 카드';
      if (c.cancelled){ add(n, '다음 신규 이벤트 가능', c.nextEvent, false); return; }
      add(n, '실적 마감', c.deadline, true);
      if (!c.benefitDone) add(n, '혜택 지급일', c.benefitDate, false);
      add(n, '해지 가능', c.cancelAvail, false);
      add(n, '다음 신규 이벤트 가능', c.nextEvent, false);
    }); },
    'telecom_lines': function(d, add){ (d.lines || []).forEach(function(l){
      var n = join([CAR[l.carrier] || l.carrier, l.device || l.plan]) || '이름 없는 회선';
      add(n, '약정·할인 끝', l.endDate, true);
      add(n, '할부 끝', l.installEnd, false);
      add(n, '요금제 바꾸기·해지 가능(의무유지 끝)', plusM(l.startDate, 3), false);
    }); }
  };
  function days(date, today){ return Math.round((Date.parse(date + 'T00:00:00Z') - Date.parse(today + 'T00:00:00Z')) / 864e5); }
  function latest(doc){ var b = null; ((doc && doc.slots) || []).forEach(function(s){ if (s && s.data && (!b || (s.savedAt || '') > (b.savedAt || ''))) b = s; }); return b; }
  function read(key, data, today){
    var out = [], P = PAGES[key];
    READ[key](data || {}, function(name, what, date, end){
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date || '') || isNaN(Date.parse(date))) return;
      out.push({ src: P.n, page: P.page, name: String(name), what: what, date: date, d: days(date, today), end: !!end });
    });
    return out;
  }
  function calc(docs, today){
    var items = [], saved = {};
    Object.keys(PAGES).forEach(function(k){ var s = latest((docs || {})[k]); if (!s) return; saved[k] = s.savedAt || ''; items = items.concat(read(k, s.data, today)); });
    items.sort(function(a, b){ return a.date < b.date ? -1 : a.date > b.date ? 1 : a.name < b.name ? -1 : 1; });
    return { items: items, saved: saved };
  }
  root.sfDeadlines = calc; root.sfDeadlines.PAGES = PAGES; root.sfDeadlines.read = read;
})(typeof window !== 'undefined' ? window : this);
