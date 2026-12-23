/* 경제지표 실제 발표일 공통 (177) — 기관이 공개한 일정 그대로. 해마다 11~12월에 다음 해 치를 더하면 됨(update_list econ-calendar)
 * 쓰는 곳: /schedule/. 쓰는 법: SF_ECON.month(연도, 월0부터) → [{date 한국 날짜, title, memo, sure}] / 자료 없는 달이면 null
 * 날짜는 원 기관 현지 날짜로 적고, 한국 날짜·시각은 여기서 계산(미국 서머타임 반영). 옛 문법만 씀(VM node v12)
 * 출처(2026-12-23 확인): 연준 fomccalendars.htm(2026-11-12 수정판 — 12월 회의 없음, 10월은 전략 회의라 금리 결정 없음)
 *   미국 노동통계국 bls.gov/schedule/2027/home.htm · 미국 경제분석국 bea.gov/news/schedule/next-year · 한국은행 2026-10-29 발표
 */
(function(){
  var D = {
    from: '2026-12', to: '2027-12', checked: '2026-12-23',
    fomc: ['2026-12-09','2027-01-27','2027-03-17','2027-04-28','2027-06-09','2027-07-28','2027-09-15','2027-11-17'],   // 결정 발표일(둘째 날, 미국 오후 2시)
    fomcStrategy: ['2027-10-27'],
    nfp: ['2027-01-08','2027-02-05','2027-03-05','2027-04-02','2027-05-07','2027-06-04','2027-07-02','2027-08-06','2027-09-03','2027-10-08','2027-11-05','2027-12-03'],
    cpi: ['2026-12-10','2027-01-13','2027-02-11','2027-03-10','2027-04-13','2027-05-12','2027-06-10','2027-07-14','2027-08-11','2027-09-14','2027-10-14','2027-11-10','2027-12-10'],
    ppi: ['2027-01-14','2027-02-12','2027-03-12','2027-04-14','2027-05-13','2027-06-11','2027-07-15','2027-08-10','2027-09-10','2027-10-15','2027-11-12','2027-12-15'],
    pce: ['2026-12-23','2027-01-28','2027-02-25','2027-03-31','2027-04-29','2027-05-27','2027-06-25','2027-07-29','2027-08-25','2027-09-30','2027-10-28','2027-11-24','2027-12-22'],
    gdp: ['2027-01-28','2027-04-29','2027-07-29','2027-10-28'],   // 속보치
    bok: ['2027-01-14','2027-02-25','2027-04-09','2027-05-27','2027-07-15','2027-08-26','2027-10-15','2027-11-25'],
    bokOutlook: ['2027-02-25','2027-05-27','2027-08-26','2027-11-25']   // 경제전망·점도표
  };
  function p2(n){ return (n < 10 ? '0' : '') + n; }
  function parse(s){ var a = s.split('-'); return new Date(+a[0], a[1] - 1, +a[2]); }
  function f(d){ return d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate()); }
  // 미국 서머타임: 3월 둘째 일요일 ~ 11월 첫째 일요일 전날
  function dst(s){ var y = +s.slice(0, 4), a = new Date(y, 2, 1), b = new Date(y, 10, 1); a = new Date(y, 2, 1 + (7 - a.getDay()) % 7 + 7); b = new Date(y, 10, 1 + (7 - b.getDay()) % 7); var d = parse(s); return d >= a && d < b; }
  function next(s){ var d = parse(s); d.setDate(d.getDate() + 1); return f(d); }
  function prevM(s){ var m = +s.slice(5, 7) - 1; return (m || 12) + '월'; }
  function build(){
    var out = [];
    function add(date, title, memo){ out.push({date: date, title: title, memo: memo, sure: true}); }
    function am(s){ return '한국 밤 ' + (dst(s) ? '9' : '10') + '시 30분'; }
    D.fomc.forEach(function(s){ add(next(s), 'FOMC 금리결정', '한국 새벽 ' + (dst(s) ? 3 : 4) + '시 발표 (미국 ' + (+s.slice(5, 7)) + '/' + (+s.slice(8)) + ' 오후 2시) · 연준 공개 일정, 직전 회의 전까지는 잠정'); });
    D.fomcStrategy.forEach(function(s){ add(s, 'FOMC 전략 회의 (금리 결정 없음)', '미국 ' + (+s.slice(5, 7)) + '/' + (+s.slice(8) - 1) + '~' + (+s.slice(8)) + ' · 통화정책 전략을 논의하는 회의'); });
    D.nfp.forEach(function(s){ add(s, '미국 고용보고서', prevM(s) + '분 · ' + am(s) + ' · 미국 노동통계국'); });
    D.cpi.forEach(function(s){ add(s, '미국 CPI', prevM(s) + '분 소비자물가 · ' + am(s) + ' · 미국 노동통계국'); });
    D.ppi.forEach(function(s){ add(s, '미국 PPI', prevM(s) + '분 생산자물가 · ' + am(s) + ' · 미국 노동통계국'); });
    D.pce.forEach(function(s){ add(s, '미국 PCE 물가', prevM(s) + '분 · ' + am(s) + ' · 미국 경제분석국'); });
    D.gdp.forEach(function(s){ add(s, '미국 GDP 속보치', '직전 분기 · ' + am(s) + ' · 미국 경제분석국'); });
    D.bok.forEach(function(s){ add(s, '한은 금통위 금리결정', '오전 발표' + (D.bokOutlook.indexOf(s) >= 0 ? ' · 경제전망·점도표 같이 나옴' : '') + ' · 한국은행 공개 일정'); });
    out.sort(function(a, b){ return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
    return out;
  }
  var all = null;
  window.SF_ECON = {data: D, all: function(){ return all || (all = build()); },
    month: function(y, m){ var k = y + '-' + p2(m + 1); if (k < D.from || k > D.to) return null; return this.all().filter(function(e){ return e.date.slice(0, 7) === k; }); }};
})();
