/* ============================================
   스윙파머 공통 스크립트 (common.js) v7 (115: v18 — 방문 날짜 기록·🧭 지도 버튼 / 121: v19 — 내 메뉴 트리 /sf-tree.js 읽기 / 129: v23·v24 — sf-tree ?v=13·14 / 132: v25 — sf-tree ?v=15 넓이 끌기 / 140: v26 — 관리자 4번째 UID(외부용 계정)·sf-tree ?v=16 / 141: v27 — 차트 선 켜고 끄기(SVG+.lg 범례 자동, Chart.js 범례 커서))
   - 인증 게이트 (Firebase Auth, 관리자 전용)
   - 상단 고정 헤더 (메인 링크 + 글자크기 + 다크모드)
   - 다크모드 (localStorage 저장)
   - 글자크기 4단계 (작게/기본/크게/더크게)
   사용법: 각 페이지 <head> 또는 <body> 끝에
   <script src="/common.js"></script> 한 줄 추가
   ============================================ */

/* ── 관리자 UID (사이트 전체에서 여기 한 곳만 고침) ──
   auth-guard.js · sf-slots.js · 이 파일 · VM api_server.py 가 모두 이 줄을 읽음.
   UID를 바꾸거나 추가하면: 이 줄 수정 → 전 페이지 common.js ?v= 올림 → VM git pull (api_server는 다음 요청부터 자동 반영).
   첫 번째 UID = 저장 슬롯(Firestore calc_data/{UID}) 위치. 순서 바꾸면 기존 저장 슬롯이 안 보임. */
window.SF_ADMIN_UIDS = Object.freeze(['1JrHgD2bpTRjrS2jw7MbpHciBph1','Ydd8v6LCN2TPjkqKD4DejLSWwaL2','NvfkyqGneQMRIsOoQm6gD8udHqk2','DwZTLdBWiUVNXaifJxW6yg371rI2']);   // (107) 3번째 = Claude 작업용 계정 aichatetc@gmail.com. (140) 4번째 = 사용자 외부용 swingfarmer2026@gmail.com(읽기·쓰기 다 됨, 내 메뉴 트리는 owner 칸 공유). 맨 앞 UID는 저장(calc_data) 문서 주인이라 순서 바꾸지 말 것

/* ── 인증 게이트 (눈가림) ── */
/* ── Firebase 초기화 (공용) ── */
var _sfFirebaseReady = (function(){
  var ADMIN_UIDS = window.SF_ADMIN_UIDS;
  var FB_CFG = {apiKey:'AIzaSyB-Ynu-KdYL4sqPers2XnPt5dEEsKsXvMY',authDomain:'swingfarmer-board01.firebaseapp.com',projectId:'swingfarmer-board01'};
  var _auth = null;
  var _resolve;
  var _promise = new Promise(function(r){ _resolve = r; });

  window._sfAuth = null;  // 외부 접근용

  return {
    promise: _promise,
    init: function(mods) {
      var initializeApp = mods[0].initializeApp, getApps = mods[0].getApps;
      var getAuth = mods[1].getAuth;
      var app = getApps().length ? getApps()[0] : initializeApp(FB_CFG);
      _auth = getAuth(app);
      window._sfAuth = _auth;
      _resolve(_auth);
      return { auth: _auth, mods: mods, ADMIN_UIDS: ADMIN_UIDS, FB_CFG: FB_CFG };
    }
  };
})();

/* ── API 토큰 부착 fetch (공용) ── */
window.sfApiFetch = function(url, opts) {
  opts = opts || {};
  var method = (opts.method || 'GET').toUpperCase();

  // GET은 토큰 불필요
  if (method === 'GET') {
    return fetch(url, opts).then(function(r) {
      return r.json().then(function(d) { return {ok: r.ok, status: r.status, data: d}; });
    });
  }

  // POST/PUT/DELETE: Firebase ID Token 부착
  if (!window._sfAuth || !window._sfAuth.currentUser) {
    return Promise.resolve({ok: false, status: 401, data: {error: '로그인 필요'}});
  }

  return window._sfAuth.currentUser.getIdToken().then(function(token) {
    opts.headers = opts.headers || {};
    opts.headers['Authorization'] = 'Bearer ' + token;
    return fetch(url, opts).then(function(r) {
      return r.json().then(function(d) { return {ok: r.ok, status: r.status, data: d}; });
    });
  });
};

(function(){
  var ADMIN_UIDS = window.SF_ADMIN_UIDS;

  // 이미 인증된 세션 체크
  var cached = false;
  try { cached = sessionStorage.getItem('sf_authed') === '1'; } catch(e){}

  // 캐시 안 됐으면 게이트 오버레이 삽입
  if (!cached) {
    var overlay = document.createElement('div');
    overlay.id = 'sf-auth-gate';
    overlay.style.cssText = 'position:fixed;inset:0;z-index:999999;background:rgba(245,247,250,0.97);display:flex;align-items:center;justify-content:center;flex-direction:column;font-family:-apple-system,BlinkMacSystemFont,sans-serif';
    overlay.innerHTML = '<div style="text-align:center;max-width:360px;padding:40px">'
      + '<div style="font-size:48px;margin-bottom:16px">🔒</div>'
      + '<div style="font-size:20px;font-weight:800;color:#1F4E78;margin-bottom:8px">스윙파머 금융도구</div>'
      + '<div style="font-size:14px;color:#666;margin-bottom:24px;line-height:1.6">개인 전용 공간입니다.<br>관리자 로그인이 필요합니다.</div>'
      + '<button id="sf-gate-login" style="background:#1F4E78;color:#fff;border:none;padding:14px 32px;border-radius:10px;font-size:15px;font-weight:700;cursor:pointer;box-shadow:0 2px 10px rgba(31,78,120,0.3)">🔑 Google 로그인</button>'
      + '<div id="sf-gate-msg" style="margin-top:16px;font-size:13px;color:#dc2626;display:none"></div>'
      + '</div>';
    if (document.body) document.body.appendChild(overlay);
    else document.addEventListener('DOMContentLoaded', function(){ document.body.appendChild(overlay); });
  }

  // Firebase 항상 로드 (게이트 + API 토큰 둘 다 필요)
  Promise.all([
    import('https://www.gstatic.com/firebasejs/12.14.0/firebase-app.js'),
    import('https://www.gstatic.com/firebasejs/12.14.0/firebase-auth.js')
  ]).then(function(mods){
    var fb = _sfFirebaseReady.init(mods);
    var auth = fb.auth;
    var onAuthStateChanged = mods[1].onAuthStateChanged;
    var GoogleAuthProvider = mods[1].GoogleAuthProvider, signInWithPopup = mods[1].signInWithPopup;

    function unlock(){
      try { sessionStorage.setItem('sf_authed','1'); } catch(e){}
      var g = document.getElementById('sf-auth-gate');
      if(g) g.style.display = 'none';
    }
    function showErr(msg){
      var m = document.getElementById('sf-gate-msg');
      if(m){ m.textContent = msg; m.style.display = 'block'; }
    }

    onAuthStateChanged(auth, function(user){
      if(user && ADMIN_UIDS.indexOf(user.uid) !== -1){ unlock(); }
      else if(user && !cached){ showErr('관리자 계정이 아닙니다. (' + (user.email||'') + ')'); }
    });

    // 게이트 로그인 버튼 (캐시 안 됐을 때만)
    if (!cached) {
      var provider = new GoogleAuthProvider();
      provider.setCustomParameters({ prompt: 'select_account' });
      function bindLogin(){
        var btn = document.getElementById('sf-gate-login');
        if(!btn) return;
        btn.addEventListener('click', function(){
          btn.textContent = '로그인 중...'; btn.disabled = true;
          signInWithPopup(auth, provider).catch(function(e){
            btn.textContent = '🔑 Google 로그인'; btn.disabled = false;
            if(e.code !== 'auth/popup-closed-by-user') showErr('로그인 실패: ' + e.message);
          });
        });
      }
      if(document.getElementById('sf-gate-login')) bindLogin();
      else document.addEventListener('DOMContentLoaded', bindLogin);
    }
  }).catch(function(e){
    console.warn('Auth gate: Firebase load failed', e);
    var g = document.getElementById('sf-auth-gate');
    if(g) g.style.display = 'none';
  });
})();

(function () {
  'use strict';

  var MAIN_URL = '/';

  // ---------- 0. (115) 마지막으로 연 날 기록 — /guide/ 「🕒 마지막으로 본 날」이 읽음 ----------
  // localStorage sf-visit:경로 = 'YYYY-MM-DD'(한국 날짜). 이 브라우저에만 남음(PC·폰 따로). 첫 기록일 = sf-visit-start
  try {
    var vp = location.pathname.replace(/index\.html$/, '');
    var vd = (typeof sfDate === 'function') ? sfDate() : new Date(Date.now() + 9 * 36e5).toISOString().slice(0, 10);
    if (vp && vp !== '/404.html') {
      localStorage.setItem('sf-visit:' + vp, vd);
      if (!localStorage.getItem('sf-visit-start')) localStorage.setItem('sf-visit-start', vd);
    }
  } catch (e) {}

  // ---------- 1. 공통 스타일 주입 ----------
  var css = `
  :root {
    --sf-font-scale: 1;
  }
  /* 헤더 높이만큼 본문 밀기 */
  body { padding-top: 56px !important; }

  /* === 공통 헤더 === */
  #sf-header {
    position: fixed; top: 0; left: 0; right: 0; height: 56px; z-index: 99999;
    background: #1F4E78; color: #fff;
    display: flex; align-items: center; justify-content: space-between;
    padding: 0 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.15);
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Malgun Gothic', sans-serif;
  }
  #sf-header .sf-logo {
    display: flex; align-items: center; gap: 8px;
    color: #fff; text-decoration: none; font-weight: 800; font-size: 17px;
    letter-spacing: -0.3px; cursor: pointer;
  }
  #sf-header .sf-logo:hover { opacity: 0.85; }
  #sf-header .sf-logo .sf-logo-icon {
    width: 28px; height: 28px; display: block; flex-shrink: 0;
  }
  #sf-header .sf-tools { display: flex; align-items: center; gap: 6px; }
  #sf-header .sf-btn {
    background: rgba(255,255,255,0.14); border: none; color: #fff;
    width: 36px; height: 36px; border-radius: 8px; cursor: pointer;
    font-size: 15px; display: flex; align-items: center; justify-content: center;
    transition: background 0.15s; padding: 0; line-height: 1;
    text-decoration: none;
  }
  #sf-header .sf-btn:hover { background: rgba(255,255,255,0.28); }
  #sf-header .sf-btn.wide { width: auto; padding: 0 10px; font-size: 13px; font-weight: 600; gap: 4px; }
  #sf-header .sf-fontsize { display: flex; align-items: center; gap: 3px; background: rgba(255,255,255,0.1); border-radius: 8px; padding: 3px; }
  #sf-header .sf-fontsize button {
    background: transparent; border: none; color: #fff; cursor: pointer;
    width: 30px; height: 30px; border-radius: 6px; font-weight: 700;
    display: flex; align-items: center; justify-content: center; padding: 0;
    transition: background 0.15s;
  }
  #sf-header .sf-fontsize button:hover { background: rgba(255,255,255,0.2); }
  #sf-header .sf-fontsize button.active { background: #fff; color: #1F4E78; }
  #sf-header .sf-fontsize .sf-a-sm { font-size: 11px; }
  #sf-header .sf-fontsize .sf-a-md { font-size: 14px; }
  #sf-header .sf-fontsize .sf-a-lg { font-size: 17px; }
  #sf-header .sf-fontsize .sf-a-xl { font-size: 20px; }
  #sf-header .sf-fontsize .sf-divider { font-size: 12px; opacity: 0.4; }

  @media (max-width: 600px) {
    #sf-header { padding: 0 10px; }
    #sf-header .sf-logo { font-size: 15px; }
    #sf-header .sf-btn.label-hide span.txt { display: none; }
    #sf-header .sf-fontsize .sf-a-lg { display: none; }

    /* (171) 폰: 작은 버튼은 보이는 크기 그대로 두고 눌리는 범위만 넓힘 */
    .info-btn, .back-link, .home-toggle, .btn-x, .del-btn, .btn-del, .weight-btn, .hold-btn { position: relative; }
    .info-btn::after, .back-link::after, .home-toggle::after, .btn-x::after, .del-btn::after, .btn-del::after, .weight-btn::after, .hold-btn::after {
      content: ''; position: absolute; top: -8px; bottom: -8px; left: -3px; right: -3px; }
    .info-btn::after { left: -8px; right: -8px; }
    /* (171) 폰: 팝업 창이 떠 있으면 저장 버튼(파란 동그라미)이 창 안 버튼을 가리지 않게 숨김 */
    body:has(.modal-overlay.open, .modal-overlay.active, .modal-overlay.show, .modal-bg.show, .modal.show, .sm-modal-bg.active, .sig-modal-bg.open, .timer-modal.show) #sfSlotTrigger { display: none !important; }
  }

  /* 글자크기 - body zoom (헤더는 고정 크기 유지) */
  #sf-content-zoom { }

  /* ── 브레드크럼 ── */
  #sf-breadcrumb {
    max-width: var(--sf-max-w, 960px); margin: 0 auto; padding: 6px 20px 0;
    font-size: 12px; color: #888; line-height: 1.5;
  }
  #sf-breadcrumb a { color: #1F4E78; text-decoration: none; }
  #sf-breadcrumb a:hover { text-decoration: underline; }
  #sf-breadcrumb .sf-bc-sep { margin: 0 5px; opacity: 0.5; }
  #sf-breadcrumb .sf-bc-cur { color: #333; font-weight: 600; }
  body.sf-dark #sf-breadcrumb { color: #71717a; }
  body.sf-dark #sf-breadcrumb a { color: #60a5fa; }
  body.sf-dark #sf-breadcrumb .sf-bc-cur { color: #e4e4e7; }
  @media (max-width: 600px) { #sf-breadcrumb { padding: 4px 12px 0; font-size: 11px; } }

  /* ============ 다크모드 ============ */
  body.sf-dark {
    background: #14181f !important;
    color: #d8dde5 !important;
  }
  body.sf-dark .panel,
  body.sf-dark .card,
  body.sf-dark .section,
  body.sf-dark .category,
  body.sf-dark .content,
  body.sf-dark .selector-box,
  body.sf-dark .case-info,
  body.sf-dark .stat,
  body.sf-dark .crash-card,
  body.sf-dark .manual,
  body.sf-dark .summary-grid > *,
  body.sf-dark .link-card,
  body.sf-dark .stock-item {
    background: #1e242e !important;
    color: #d8dde5 !important;
    border-color: #2c333f !important;
  }
  body.sf-dark h1, body.sf-dark h2, body.sf-dark h3 {
    color: #6ba3e0 !important;
    border-color: #6ba3e0 !important;
  }
  body.sf-dark .card-title,
  body.sf-dark .stat-value,
  body.sf-dark .stock-name { color: #6ba3e0 !important; }
  body.sf-dark .desc,
  body.sf-dark .card-desc,
  body.sf-dark .panel-sub,
  body.sf-dark .cat-desc,
  body.sf-dark .stat-label,
  body.sf-dark .stock-note,
  body.sf-dark p { color: #aab3c0 !important; }
  body.sf-dark a { color: #6ba3e0; }
  body.sf-dark .back-link { color: #6ba3e0 !important; }
  body.sf-dark input,
  body.sf-dark select,
  body.sf-dark textarea {
    background: #2a313d !important;
    color: #e8ecf2 !important;
    border-color: #3a4250 !important;
  }
  body.sf-dark table th { background: #2a4a6e !important; }
  body.sf-dark table td { border-color: #2c333f !important; }
  body.sf-dark table tr:nth-child(even) { background: #232a35 !important; }
  body.sf-dark .info-box { background: #1a2c42 !important; color: #aac7e8 !important; }
  body.sf-dark .disclaimer { background: #1e242e !important; color: #aab3c0 !important; border-color: #2c333f !important; }
  body.sf-dark .tag { background: #2a313d !important; color: #aab3c0 !important; }
  /* 그라데이션 컬러 카드는 살짝 어둡게 */
  body.sf-dark .card.large[style*="gradient"] { filter: brightness(0.85); }
  /* 검은 위젯 띠는 그대로 둠 */

  /* 다크 토글된 헤더 표시 */
  body.sf-dark #sf-header { background: #11151b; box-shadow: 0 2px 8px rgba(0,0,0,0.4); }

  /* === 금액 한글표기 (data-won 마커) === */
  .sf-won-kor { font-size: 12px; color: #1F4E78; font-weight: 600; margin-top: 3px; min-height: 15px; line-height: 1.4; }
  body.sf-dark .sf-won-kor { color: #6ba3e0; }
  `;

  // 검색엔진 색인 차단 (전 페이지 공통)
  if (!document.querySelector('meta[name="robots"]')) {
    var nx = document.createElement('meta'); nx.name = 'robots'; nx.content = 'noindex,nofollow';
    document.head.appendChild(nx);
  }

  var styleEl = document.createElement('style');
  styleEl.id = 'sf-common-style';
  styleEl.textContent = css;
  document.head.appendChild(styleEl);

  // ---------- 2. 헤더 DOM 생성 ----------
  function buildHeader() {
    var header = document.createElement('div');
    header.id = 'sf-header';
    header.innerHTML =
      '<a class="sf-logo" href="' + MAIN_URL + '">' +
        '<svg class="sf-logo-icon" viewBox="0 0 32 32" aria-hidden="true"><rect x="0.5" y="0.5" width="31" height="31" rx="6" fill="#FFFFFF" stroke="#CBD5E1"/><g stroke="#E2E8F0" stroke-width="1"><line x1="9" y1="9" x2="27" y2="9"/><line x1="9" y1="15" x2="27" y2="15"/><line x1="9" y1="21" x2="27" y2="21"/></g><g stroke="#94A3B8" stroke-width="1.4" stroke-linecap="round"><line x1="6" y1="5" x2="6" y2="26"/><line x1="6" y1="26" x2="27" y2="26"/><line x1="4" y1="9" x2="6" y2="9"/><line x1="4" y1="15" x2="6" y2="15"/><line x1="4" y1="21" x2="6" y2="21"/></g><path d="M 8.5 22 L 13.5 16 L 18 19 L 26 8.5" stroke="#16A34A" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>' +  // 091: 📈 이모지 → favicon.svg와 같은 그림(기기마다 이모지 모양 달라서)
        '<span>스윙파머</span>' +
      '</a>' +
      '<div class="sf-tools">' +
        '<div class="sf-fontsize" title="글자 크기">' +
          '<button class="sf-a-sm" data-size="0.9" title="작게">A</button>' +
          '<button class="sf-a-md" data-size="1" title="기본">A</button>' +
          '<button class="sf-a-lg" data-size="1.2" title="크게">A</button>' +
          '<button class="sf-a-xl" data-size="1.4" title="더 크게">A</button>' +
        '</div>' +
        '<a class="sf-btn" href="/guide/" title="사이트 사용 지도 — 언제·어떤 장에 무엇을 볼지">🧭</a>' +   // (115)
        '<button class="sf-btn" id="sf-dark-toggle" title="다크모드">🌙</button>' +
      '</div>';
    document.body.insertBefore(header, document.body.firstChild);
  }

  // ---------- 3. 다크모드 ----------
  function applyDark(on) {
    if (on) {
      document.body.classList.add('sf-dark');
      var t = document.getElementById('sf-dark-toggle');
      if (t) t.textContent = '☀️';
    } else {
      document.body.classList.remove('sf-dark');
      var t2 = document.getElementById('sf-dark-toggle');
      if (t2) t2.textContent = '🌙';
    }
    syncChartTheme();
  }

  // ---------- 3-1. 차트(Chart.js) 테마 연동 (078) ----------
  // 페이지 코드를 안 고치고 공통에서 처리: 다크/라이트에 맞춰 축 글씨·격자선 색을 바꾸고,
  // 배경에 묻히는 선 색(다크에서 아주 어두운 색, 라이트에서 아주 밝은 회색)만 보정.
  // 빨강·파랑 등 의미가 있는 색은 건드리지 않음. 원래 색은 기억해 뒀다가 테마를 되돌리면 복원.
  var CH_STORE = (typeof WeakMap !== 'undefined') ? new WeakMap() : null;
  var chartPluginDone = false;
  var chDefOrig = null;
  // 페이지가 원래 다크로 만들어졌는지 (common-dark.css 사용). 원래 테마일 때는 페이지가 정한 색을 그대로 두고,
  // 반대 테마로 바뀌었을 때만 보정함.
  function chNativeDark() { return !!document.querySelector('link[href*="common-dark.css"]'); }

  function chParse(s) {
    if (typeof s !== 'string') return null;
    s = s.trim().toLowerCase();
    var m;
    if (s === 'white') s = '#ffffff'; else if (s === 'black') s = '#000000';
    if ((m = s.match(/^#([0-9a-f]{3,8})$/))) {
      var h = m[1];
      if (h.length === 3 || h.length === 4) h = h.replace(/./g, '$&$&');
      if (h.length !== 6 && h.length !== 8) return null;
      return { r: parseInt(h.substr(0, 2), 16), g: parseInt(h.substr(2, 2), 16), b: parseInt(h.substr(4, 2), 16),
               a: h.length === 8 ? parseInt(h.substr(6, 2), 16) / 255 : 1 };
    }
    if ((m = s.match(/^rgba?\(([^)]+)\)$/))) {
      var p = m[1].split(/[\s,\/]+/).filter(Boolean).map(parseFloat);
      if (p.length < 3 || p.some(isNaN)) return null;
      return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
    }
    return null;
  }
  function chLum(c) {
    function f(v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  }
  function chSat(c) {
    var mx = Math.max(c.r, c.g, c.b) / 255, mn = Math.min(c.r, c.g, c.b) / 255;
    if (mx === mn) return 0;
    var l = (mx + mn) / 2;
    return (mx - mn) / (l > 0.5 ? (2 - mx - mn) : (mx + mn));
  }
  function chOut(r, g, b, a) {
    r = Math.round(r); g = Math.round(g); b = Math.round(b);
    return a < 1 ? 'rgba(' + r + ',' + g + ',' + b + ',' + (Math.round(a * 100) / 100) + ')' : 'rgb(' + r + ',' + g + ',' + b + ')';
  }
  // kind: 'text'(축·범례 글씨) / 'grid'(격자·축선) / 'data'(데이터 선·막대) / 'backdrop'(레이더 눈금 배경)
  function chThemed(val, kind, dark) {
    var c = chParse(val);
    if (!c) return val;
    var neutral = chSat(c) < 0.2, L = chLum(c);
    if (kind === 'backdrop') return dark ? 'rgba(0,0,0,0)' : val;
    if (kind === 'text') {
      if (neutral) return dark ? '#aab3c0' : '#555555';
      if (dark && L < 0.14) return chOut(c.r + (255 - c.r) * 0.55, c.g + (255 - c.g) * 0.55, c.b + (255 - c.b) * 0.55, c.a);
      return val;
    }
    if (kind === 'grid') {
      if (c.a === 0 || !neutral) return val;
      return dark ? 'rgba(255,255,255,0.09)' : 'rgba(0,0,0,0.08)';
    }
    // data
    if (dark && L < 0.14) {
      if (neutral) return chOut(200, 206, 216, c.a);
      return chOut(c.r + (255 - c.r) * 0.55, c.g + (255 - c.g) * 0.55, c.b + (255 - c.b) * 0.55, c.a);
    }
    if (!dark && neutral && L > 0.75 && c.a >= 0.5) return chOut(85, 85, 85, c.a);
    return val;
  }
  function chSlot(store, obj, key, kind, dark, id, keepOrig) {
    if (!obj) return;
    var cur = obj[key];
    if (typeof cur !== 'string' && !Array.isArray(cur)) return;
    var rec = store[id];
    var same = rec && (Array.isArray(cur) ? (Array.isArray(rec.applied) && cur.join('|') === rec.applied.join('|')) : cur === rec.applied);
    if (!same) rec = store[id] = { orig: Array.isArray(cur) ? cur.slice() : cur, applied: null };   // 페이지가 값을 새로 넣은 경우
    var next = keepOrig ? (Array.isArray(rec.orig) ? rec.orig.slice() : rec.orig)
      : Array.isArray(rec.orig)
        ? rec.orig.map(function (v) { return typeof v === 'string' ? chThemed(v, kind, dark) : v; })
        : chThemed(rec.orig, kind, dark);
    rec.applied = next;
    obj[key] = next;
  }
  function chApply(chart) {
    if (!CH_STORE || !chart || !chart.config) return;
    var dark = document.body.classList.contains('sf-dark');
    var nat = (dark === chNativeDark());
    var store = CH_STORE.get(chart);
    if (!store) { store = {}; CH_STORE.set(chart, store); }
    var opt = chart.config.options || {};
    var scales = opt.scales || {};
    Object.keys(scales).forEach(function (id) {
      var s = scales[id];
      if (!s || typeof s !== 'object') return;
      chSlot(store, s.ticks, 'color', 'text', dark, 's.' + id + '.ticks', nat);
      chSlot(store, s.ticks, 'backdropColor', 'backdrop', dark, 's.' + id + '.backdrop', nat);
      chSlot(store, s.title, 'color', 'text', dark, 's.' + id + '.title', nat);
      chSlot(store, s.pointLabels, 'color', 'text', dark, 's.' + id + '.pl', nat);
      chSlot(store, s.grid, 'color', 'grid', dark, 's.' + id + '.grid', nat);
      chSlot(store, s.border, 'color', 'grid', dark, 's.' + id + '.border', nat);
      chSlot(store, s.angleLines, 'color', 'grid', dark, 's.' + id + '.angle', nat);
    });
    var pl = opt.plugins || {};
    if (pl.legend) chSlot(store, pl.legend.labels, 'color', 'text', dark, 'legend', nat);
    chSlot(store, pl.title, 'color', 'text', dark, 'title', nat);
    chSlot(store, pl.subtitle, 'color', 'text', dark, 'subtitle', nat);
    var dsl = (chart.config.data && chart.config.data.datasets) || [];
    dsl.forEach(function (ds, i) {
      if (!ds) return;
      ['borderColor', 'backgroundColor', 'pointBackgroundColor', 'pointBorderColor'].forEach(function (k) {
        // 원형 차트의 흰 구분선 등은 그대로 둠 (다크에서만 어두운 색 보정)
        chSlot(store, ds, k, 'data', dark, 'd.' + i + '.' + k, nat);
      });
    });
  }
  function chDefaults() {
    var C = window.Chart;
    if (!C || !C.defaults) return;
    var dark = document.body.classList.contains('sf-dark');
    if (!chDefOrig) chDefOrig = { color: C.defaults.color, borderColor: C.defaults.borderColor };
    if (dark === chNativeDark()) {          // 원래 테마 → 페이지/라이브러리 기본값 그대로
      C.defaults.color = chDefOrig.color;
      C.defaults.borderColor = chDefOrig.borderColor;
      return;
    }
    C.defaults.color = dark ? '#aab3c0' : '#555555';
    C.defaults.borderColor = dark ? 'rgba(255,255,255,0.09)' : 'rgba(0,0,0,0.08)';
  }
  function chEach(fn) {
    var C = window.Chart;
    if (!C || !C.instances) return;
    Object.keys(C.instances).forEach(function (k) { try { fn(C.instances[k]); } catch (e) {} });
  }
  function setupChartTheme() {
    var C = window.Chart;
    if (!C || !C.register || chartPluginDone) return !!chartPluginDone;
    chartPluginDone = true;
    chDefaults();
    try {
      // 차트가 만들어지거나 갱신될 때마다 현재 테마 색을 입힘
      C.register({ id: 'sfTheme', beforeUpdate: function (chart) { try { chApply(chart); } catch (e) {} } });
    } catch (e) {}
    chEach(function (ch) { ch.update('none'); });   // 이미 그려진 차트
    return true;
  }
  window.sfSyncChartTheme = function () { syncChartTheme(); };   // 페이지에서 직접 부를 일이 있을 때용
  function syncChartTheme() {
    if (!window.Chart) return;
    if (!chartPluginDone) { setupChartTheme(); return; }
    chDefaults();
    chEach(function (ch) { ch.update('none'); });
  }

  // ---------- 3-2. 넘치는 표 가로 스크롤 (078) ----------
  // 표가 화면보다 넓은데 가로 스크롤 영역이 없으면 표만 감싸서 스크롤되게 함 (주로 모바일).
  // 실제로 넘칠 때만 동작하고, 이미 스크롤되는 상자 안에 있으면 건드리지 않음.
  // (171) 폰에서 글이 긴 칸이 좁게 눌려 9줄 넘게 길어지면 표를 넓혀(560px 이상) 옆으로 밀어 보게 함 (PC에서는 안 돎)
  function widenTallTable(tb) {
    if (tb.sfWide || tb.style.minWidth || getComputedStyle(tb).display !== 'table') return;
    var rows = tb.rows, n = Math.min(rows.length, 40);
    for (var r = 0; r < n; r++) {
      for (var c = 0; c < rows[r].cells.length; c++) {
        var cell = rows[r].cells[c];
        if (cell.offsetHeight < 150 || cell.offsetWidth > 180 || cell.textContent.trim().length < 15) continue;
        var cs = getComputedStyle(cell), lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.5;
        if (cell.offsetHeight / lh >= 9) { tb.sfWide = true; tb.style.minWidth = Math.max(560, tb.offsetWidth + 260) + 'px'; return; }
      }
    }
  }
  function fixTableOverflow() {
    var tables = document.querySelectorAll('table');
    for (var i = 0; i < tables.length; i++) {
      var tb = tables[i], par = tb.parentElement;
      if (!par || par.classList.contains('sf-table-scroll') || tb.closest('#sf-header, .sf-no-scroll-wrap')) continue;
      if (tb.offsetParent === null) continue;                 // 숨겨진 탭 안의 표는 보일 때 다시 검사
      if (window.innerWidth <= 600) widenTallTable(tb);
      if (tb.scrollWidth <= par.clientWidth + 1) continue;    // 안 넘침
      var el = par, scrolls = false;
      for (var d = 0; el && d < 4 && el !== document.body; d++, el = el.parentElement) {
        var ox = getComputedStyle(el).overflowX;
        if (ox === 'auto' || ox === 'scroll') { scrolls = true; break; }
      }
      if (scrolls) continue;
      var wrap = document.createElement('div');
      wrap.className = 'sf-table-scroll';
      wrap.style.cssText = 'overflow-x:auto;-webkit-overflow-scrolling:touch;max-width:100%';   // 다크 전용 페이지는 common.css를 안 써서 직접 지정
      par.insertBefore(wrap, tb);
      wrap.appendChild(tb);
    }
  }
  // (171) 폰에서 옆으로 밀어 보는 표는 첫 칸(종목명·날짜 등)을 왼쪽에 고정 — 밀어도 어느 줄인지 보이게 (PC에서는 안 돎)
  //  첫 칸이 번호·별·체크박스처럼 좁으면 둘째 칸까지. 고정 폭이 화면 표 폭의 절반을 넘거나, 페이지가 이미 고정해 둔 표는 건드리지 않음.
  //  빼고 싶은 표는 class="sf-no-stick"
  var SF_STICK_HEAD = /^(#|No\.?|순위|순번|번호|★|☆|)$/;
  function solidBg(cell) {                                    // 고정 칸은 뒤 글자가 비치면 안 되니 실제로 보이는 바탕색을 겹쳐 계산
    var layers = [], el = cell;
    while (el) {
      var m = getComputedStyle(el).backgroundColor.match(/[\d.]+/g);
      if (m && /^rgba?\(/.test(getComputedStyle(el).backgroundColor)) {
        var a = m.length > 3 ? +m[3] : 1;
        if (a > 0) layers.push([+m[0], +m[1], +m[2], a]);
        if (a >= 1) break;
      }
      el = el.parentElement;
    }
    var c = document.body.classList.contains('sf-dark') ? [30, 36, 46] : [255, 255, 255];
    for (var i = layers.length - 1; i >= 0; i--) {
      var L = layers[i];
      c = [0, 1, 2].map(function (k) { return Math.round(L[k] * L[3] + c[k] * (1 - L[3])); });
    }
    return 'rgb(' + c.join(',') + ')';
  }
  function unstick(tb) {
    tb.querySelectorAll('[data-sf-stick]').forEach(function (c) {
      ['position', 'left', 'z-index', 'background-color', 'box-shadow'].forEach(function (k) { c.style.removeProperty(k); });
      if (c.dataset.sfStick) c.style.backgroundColor = c.dataset.sfStick;      // 원래 style로 준 색
      c.removeAttribute('data-sf-stick');
    });
  }
  function stickFirstCol(redo) {
    var phone = window.innerWidth <= 600;
    document.querySelectorAll('table').forEach(function (tb) {
      if (tb.offsetParent === null || tb.classList.contains('sf-no-stick') || tb.closest('#sf-header')) return;
      var box = tb.parentElement, d = 0;
      while (box && box !== document.body && d < 4 && !/auto|scroll/.test(getComputedStyle(box).overflowX)) { box = box.parentElement; d++; }
      var on = phone && box && box !== document.body && d < 4 && tb.rows.length >= 4 && tb.offsetWidth > box.clientWidth + 30;
      if (!on || redo) unstick(tb);
      if (!on) return;
      var first = null, x0 = tb.getBoundingClientRect().left;
      for (var i = 0; i < tb.rows.length && !first; i++) {
        var q = tb.rows[i];
        if (q.parentElement.tagName !== 'THEAD' && q.cells.length > 2 && q.cells[0].colSpan === 1) first = q;
      }
      if (!first) return;
      if (!first.cells[0].hasAttribute('data-sf-stick') && getComputedStyle(first.cells[0]).position === 'sticky') return;
      var hr = tb.tHead && tb.tHead.rows[tb.tHead.rows.length - 1], w1 = first.cells[0].offsetWidth, two = false;
      if (w1 <= 62 && hr && hr.cells[0] && SF_STICK_HEAD.test(hr.cells[0].textContent.trim()) && first.cells[1].colSpan === 1) two = true;
      var total = w1 + (two ? first.cells[1].offsetWidth : 0);
      if (total > box.clientWidth * 0.52) { if (two) return; unstick(tb); return; }
      var todo = [], skip = 0, sec = null;                    // skip = 위 줄 첫 칸이 아래로 합쳐진(rowspan) 남은 줄 수
      for (var r = 0; r < tb.rows.length; r++) {
        var row = tb.rows[r], x = 0;
        if (row.parentElement !== sec) { sec = row.parentElement; skip = 0; }
        if (skip > 0) { skip--; continue; }
        if (row.cells[0]) skip = row.cells[0].rowSpan - 1;
        for (var c = 0; c < (two ? 2 : 1); c++) {
          var cell = row.cells[c];
          if (!cell || cell.colSpan > 1 || cell.hasAttribute('data-sf-stick')) { if (cell) x += cell.offsetWidth; continue; }
          todo.push([cell, x, row.parentElement.tagName === 'THEAD', c === (two ? 1 : 0), solidBg(cell)]);
          x += cell.offsetWidth;
        }
      }
      var pad = parseFloat(getComputedStyle(box).paddingLeft) || 0;
      if (todo.length && getComputedStyle(tb).overflowX !== 'visible') tb.style.overflow = 'visible';   // 표에 overflow:hidden이 있으면 고정이 안 먹음
      todo.forEach(function (t) {
        var s = t[0].style;
        t[0].setAttribute('data-sf-stick', s.backgroundColor || '');
        s.setProperty('position', 'sticky', 'important');
        s.setProperty('left', (t[1] - 1 - pad) + 'px', 'important');     // pad = 표를 감싼 칸의 왼쪽 여백, -1 = 가장자리로 뒤 글자가 1px 비치는 것 막음
        s.setProperty('z-index', t[2] ? '3' : '1', 'important');
        s.setProperty('background-color', t[4], 'important');
        if (t[3]) s.setProperty('box-shadow', '1px 0 0 rgba(128,128,128,.35)');
      });
    });
  }
  function setupTableOverflow() {
    var timer = null;
    function run() { clearTimeout(timer); timer = setTimeout(function () { fixTableOverflow(); stickFirstCol(); }, 250); }
    if (typeof MutationObserver !== 'undefined') {            // 라이트·다크를 바꾸면 고정 칸 바탕색도 다시
      var wasDark = document.body.classList.contains('sf-dark');
      new MutationObserver(function () {
        var dk = document.body.classList.contains('sf-dark');
        if (dk !== wasDark) { wasDark = dk; if (window.innerWidth <= 600) setTimeout(function () { stickFirstCol(true); }, 300); }
      }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
    }
    run();
    window.addEventListener('resize', run);
    window.addEventListener('load', run);
    document.addEventListener('click', run);                  // 탭 전환 등으로 표가 새로 보일 때
    if (typeof MutationObserver !== 'undefined') {
      new MutationObserver(run).observe(document.body, { childList: true, subtree: true });
    }
  }

  // ---------- 4. 글자크기 (px 측정 방식 - 검증됨) ----------
  var sfBaseSizes = null;
  function cacheBaseSizes() {
    if (sfBaseSizes) return;
    sfBaseSizes = [];
    var sel = 'p, li, td, th, span, a, label, h1, h2, h3, h4, .card-title, .card-desc, .desc, .subtitle, .tag, .stat-value, .stat-label, .stock-name, .stock-note, .cat-desc, .panel-sub, input, select, button, blockquote';
    var nodes = document.querySelectorAll(sel);
    nodes.forEach(function (el) {
      if (el.closest && el.closest('#sf-header')) return;
      var px = parseFloat(window.getComputedStyle(el).fontSize);
      if (px) sfBaseSizes.push({el: el, base: px});
    });
  }
  function applyFontSize(scale) {
    scale = parseFloat(scale) || 1;
    document.documentElement.style.setProperty('--sf-font-scale', scale);
    cacheBaseSizes();
    sfBaseSizes.forEach(function (item) {
      item.el.style.fontSize = (item.base * scale) + 'px';
    });
    var btns = document.querySelectorAll('#sf-header .sf-fontsize button');
    btns.forEach(function (b) {
      b.classList.toggle('active', parseFloat(b.getAttribute('data-size')) === scale);
    });
  }

  // ---------- 4-B. 금액 한글표기 엔진 (data-won 마커) ----------
  // 사용법: 금액 input에 data-won 만 추가하면 바로 아래에 "1억 2,000만원" 자동 표기.
  //   - 원 단위 입력:   <input ... data-won>
  //   - 만원 단위 입력: <input ... data-won="man">
  //   - 위치를 직접 지정하려면: <div class="sf-won-kor" data-won-for="입력칸id"></div>
  // (102) 금액 한글 표기는 /sf-fmt.js의 sfKor (head에서 먼저 읽음 — 페이지 스크립트가 바로 써도 되게)
  function sfReadVal(input) {
    var raw = (input.value || '').replace(/[^0-9.\-]/g, '');
    var v = parseFloat(raw);
    if (isNaN(v)) return 0;
    if (input.getAttribute('data-won') === 'man') v *= 10000; // 만원 단위
    return v;
  }
  function sfHintFor(input) {
    // 1) 명시적 위치 지정(data-won-for) 우선
    if (input.id) {
      var ex = document.querySelector('.sf-won-kor[data-won-for="' + input.id + '"]');
      if (ex) return ex;
    }
    // 2) 이미 만든 것 재사용
    if (input.__sfHint) return input.__sfHint;
    // 3) input 바로 뒤에 자동 생성
    var hint = document.createElement('div');
    hint.className = 'sf-won-kor';
    if (input.nextSibling) input.parentNode.insertBefore(hint, input.nextSibling);
    else input.parentNode.appendChild(hint);
    input.__sfHint = hint;
    return hint;
  }
  // (096) 금액칸 쉼표: 입력칸 안에 1,234,567 처럼 쉼표를 찍어 보여줌.
  //   type=number 는 쉼표를 못 보여줘서 text 로 바꾸고, 페이지 코드가 읽는 input.value 는 쉼표 뺀 숫자를 돌려줌
  //   (페이지마다 parseFloat(el.value) 그대로 둬도 됨). [type=number] CSS 규칙은 .sf-won-num 으로 복사해 모양 유지.
  function sfComma(x) {
    var s = String(x == null ? '' : x).replace(/[^0-9.\-]/g, '');
    if (s === '' ) return '';
    var neg = s.charAt(0) === '-';
    s = s.replace(/-/g, '');
    var parts = s.split('.');
    var ip = parts[0].replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (neg ? '-' : '') + ip + (parts.length > 1 ? '.' + parts.slice(1).join('') : '');
  }
  var sfNumCssDone = false;
  function sfCloneNumberCss() {
    if (sfNumCssDone) return; sfNumCssDone = true;
    var RE = /\[type=["']?number["']?\]/g;
    function walk(list, owner) {
      var adds = [];
      for (var i = 0; i < list.length; i++) {
        var r = list[i];
        if (r.cssRules && !r.selectorText) { try { walk(r.cssRules, r); } catch (e) {} continue; }
        if (!r.selectorText || !/\[type=["']?number["']?\]/.test(r.selectorText)) continue;
        var sel = r.selectorText.split(',').filter(function (x) { return /\[type=["']?number["']?\]/.test(x); })
          .map(function (x) { return x.replace(RE, '.sf-won-num'); }).join(',');
        adds.push([i + 1, sel + '{' + r.style.cssText + '}']);
      }
      for (var k = adds.length - 1; k >= 0; k--) { try { owner.insertRule(adds[k][1], adds[k][0]); } catch (e) {} }
    }
    for (var j = 0; j < document.styleSheets.length; j++) {
      var sh = document.styleSheets[j];
      try { walk(sh.cssRules, sh); } catch (e) {}  // 다른 도메인 CSS는 못 읽음 — 건너뜀
    }
  }
  function sfAttachWon(input) {
    if (input.__sfWonBound) return;
    input.__sfWonBound = true;
    var vd = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    var comma = input.type === 'number' || input.type === 'text';
    if (input.type === 'number') {
      sfCloneNumberCss();
      var cur = vd.get.call(input);
      input.type = 'text';
      input.classList.add('sf-won-num');
      if (!input.getAttribute('inputmode')) input.setAttribute('inputmode', 'decimal');
      vd.set.call(input, cur);
    }
    var upd = function () { var v = sfReadVal(input); sfHintFor(input).textContent = Math.round(Math.abs(v)) && window.sfKor ? window.sfKor(v) : ''; };
    // (095) 슬롯 불러오기·버튼처럼 코드가 input.value를 바꿔도 표시가 따라가게 (이벤트가 안 나는 경우)
    // (096) 화면에는 쉼표, 코드가 읽을 땐 쉼표 뺀 값
    try {
      if (vd && vd.set) Object.defineProperty(input, 'value', { configurable: true,
        get: function () { var v = vd.get.call(this); return comma ? v.replace(/,/g, '') : v; },
        set: function (x) { vd.set.call(this, comma ? sfComma(x) : x); upd(); } });
    } catch (e) {}
    if (comma) {
      // 칠 때마다 쉼표 다시 찍고 커서는 같은 숫자 뒤에 둠
      input.addEventListener('input', function () {
        var disp = vd.get.call(input), pos = input.selectionStart;
        var nf = sfComma(disp);
        if (nf === disp) return;
        var keep = (pos == null ? disp.length : disp.slice(0, pos).replace(/[^0-9.\-]/g, '').length);
        vd.set.call(input, nf);
        var np = 0, c = 0;
        while (np < nf.length && c < keep) { if (/[0-9.\-]/.test(nf.charAt(np))) c++; np++; }
        try { input.setSelectionRange(np, np); } catch (e) {}
      });
      // 쉼표 바로 뒤에서 ⌫ 누르면 쉼표 앞 숫자를 지움 (안 그러면 쉼표가 다시 생겨서 안 지워지는 것처럼 보임)
      input.addEventListener('keydown', function (e) {
        var p = input.selectionStart, d = vd.get.call(input);
        if (p == null || p !== input.selectionEnd) return;
        if (e.key === 'Backspace' && p > 0 && d.charAt(p - 1) === ',') input.setSelectionRange(p - 1, p - 1);
        else if (e.key === 'Delete' && d.charAt(p) === ',') input.setSelectionRange(p + 1, p + 1);
      });
      vd.set.call(input, sfComma(vd.get.call(input)));
    }
    input.addEventListener('input', upd);
    input.addEventListener('change', upd);
    upd();
  }
  function initWonReadout() {
    document.querySelectorAll('input[data-won]').forEach(sfAttachWon);
  }
  // 동적으로 input을 추가하는 페이지는 새 input 생긴 뒤 window.sfRefreshWon() 호출
  window.sfRefreshWon = initWonReadout;

  // (101) 환율 칸: <input ... data-fx> → 아래에 「최근 환율 1,335.65원 (11-16) · 넣기」 (/data/rates.json USD_KRW, /bond/와 같은 데이터)
  //   기본값·저장값은 안 건드림. 「넣기」를 눌러야 칸에 들어감 (input 이벤트도 보냄)
  var sfFxP = null;
  function sfFx() {
    if (!sfFxP) sfFxP = fetch('/data/rates.json', {cache: 'no-cache'}).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { return d && d.rates && d.rates.USD_KRW ? {v: d.rates.USD_KRW, at: String(d.updated || '').slice(5, 10)} : null; }).catch(function () { return null; });
    return sfFxP;
  }
  window.sfFx = sfFx;
  function initFxHint() {
    var els = document.querySelectorAll('input[data-fx]');
    if (!els.length) return;
    sfFx().then(function (fx) {
      if (!fx) return;
      els.forEach(function (input) {
        if (input.__sfFx) return; input.__sfFx = true;
        var h = document.createElement('div');
        h.className = 'sf-won-kor sf-fx-hint';
        h.innerHTML = '최근 환율 ' + fx.v.toLocaleString('ko-KR', {maximumFractionDigits: 2}) + '원' + (fx.at ? ' (' + fx.at.replace('-', '/') + ')' : '') + ' · <a href="#" style="color:inherit;text-decoration:underline">넣기</a>';
        h.querySelector('a').addEventListener('click', function (e) {
          e.preventDefault(); input.value = Math.round(fx.v);
          input.dispatchEvent(new Event('input', {bubbles: true})); input.dispatchEvent(new Event('change', {bubbles: true}));
        });
        var after = input.__sfHint || input;
        if (after.nextSibling) after.parentNode.insertBefore(h, after.nextSibling); else after.parentNode.appendChild(h);
      });
    });
  }

  // (101) i 버튼 펼침 — 페이지마다 있던 toggleInfo 사본 대신 공통 (페이지가 자기 것을 두면 그걸 씀). module 스크립트 페이지에서도 됨
  if (!window.toggleInfo) window.toggleInfo = function (id) {
    var el = document.getElementById(id);
    if (el) el.style.display = (el.style.display === 'block') ? 'none' : 'block';
  };

  // ---------- 4-C. 브레드크럼 (자동 섹션 표시) ----------
  var SF_SECTIONS = {
    'news':'📰 정보·시장', 'correlation':'📰 정보·시장', 'indicators':'📰 정보·시장',
    'dashboard':'📰 정보·시장', 'market':'📰 정보·시장', 'crash-history':'📰 정보·시장',
    'macro':'📰 정보·시장', 'quotes':'📰 정보·시장', 'events':'📰 정보·시장',
    'books':'📰 정보·시장', 'data':'📰 정보·시장', 'rates':'📰 정보·시장',
    'breadth':'📰 정보·시장', 'krx':'📰 정보·시장', 'research':'📰 정보·시장',
    'heatmap':'📰 정보·시장', 'today':'📰 정보·시장',
    'free':'💰 자산·연금·파이어', 'pension':'💰 자산·연금·파이어', 'gold-calc':'💰 자산·연금·파이어',
    'assets':'💰 자산·연금·파이어', 'wealth-reports':'💰 자산·연금·파이어',
    'barbell':'💰 자산·연금·파이어', 'budget':'💰 자산·연금·파이어',
    'fire':'💰 자산·연금·파이어', 'cashflow':'💰 자산·연금·파이어',
    'stock-tools':'📈 주식·투자', 'price-compare':'📈 주식·투자', 'leverage-backtester':'📈 주식·투자',
    'risk':'📈 주식·투자', 'target-simple':'📈 주식·투자', 'target-price':'📈 주식·투자',
    'avg':'📈 주식·투자', 'us-dividend':'📈 주식·투자', 'dividend-calendar':'📈 주식·투자',
    'dividend-manager':'📈 주식·투자', 'screener':'📈 주식·투자', 'margin-ratio':'📈 주식·투자',
    'sector':'📈 주식·투자', 'momentum':'📈 주식·투자', 'similar':'📈 주식·투자',
    'strategy':'📈 주식·투자', 'valuation':'📈 주식·투자', 'return-calc':'📈 주식·투자',
    'portfolio':'🔒 개인 관리', 'rebalancing':'📈 주식·투자', 'futures':'📈 주식·투자',
    'hdsteel':'📈 주식·투자', 'hd-enc':'📈 주식·투자', 'kr-finance':'📈 주식·투자', 'etf':'📈 주식·투자', 'bond':'📈 주식·투자',
    'property':'🏠 부동산', 'realestate':'🏠 부동산', 'realestate-tracker':'🏠 부동산',
    'redevelopment':'🏠 부동산', 'landtax':'💸 세금', 'gambuk':'💸 세금',
    'tax':'💸 세금', 'corp-tax':'💸 세금', 'annual-check':'🧮 금융·생활', 'tax-calendar':'💸 세금',
    'salary':'💼 근로·회사', 'severance':'💼 근로·회사', 'severance-exec':'💼 근로·회사',
    'paygrowth':'💼 근로·회사', 'workout':'🧮 금융·생활',
    'finance-tools':'🧮 금융·생활', 'loan-switch':'🧮 금융·생활', 'insurance4':'💼 근로·회사',
    'car-compare':'🧮 금융·생활', 'telecom':'🧮 금융·생활', 'health':'🧮 금융·생활',
    'card-manager':'🧮 금융·생활', 'company':'💼 근로·회사', 'commerce':'🏠 부동산',
    'schedule':'🧮 금융·생활', 'status':'🔒 개인 관리', 'community':'🔒 개인 관리',
    'notes':'🔒 개인 관리', 'webtoon':'🔒 개인 관리', 'asset-notes':'🔒 개인 관리'
  };
  function buildBreadcrumb() {
    var path = location.pathname.replace(/\/$/,'') || '/';
    if (path === '/') return; // 메인은 생략
    var parts = path.split('/').filter(Boolean);
    var sec = SF_SECTIONS[parts[0]];
    if (!sec) return;
    var title = document.title.replace(/\s*[\|·\-–—]\s*스윙파머.*$/i,'').trim();
    var bc = document.createElement('div');
    bc.id = 'sf-breadcrumb';
    var html = '<a href="/">🏠 메인</a><span class="sf-bc-sep">›</span>';
    html += '<span>' + sec + '</span>';
    if (title && title.length < 40) {
      html += '<span class="sf-bc-sep">›</span><span class="sf-bc-cur">' + title + '</span>';
    }
    bc.innerHTML = html;
    // 헤더 바로 다음에 삽입
    var header = document.getElementById('sf-header');
    if (header && header.nextSibling) {
      header.parentNode.insertBefore(bc, header.nextSibling);
    }
  }

  // (101) 세율 공통 파일(tax-rates.js)을 못 불러왔으면 안내 — 페이지에 세율 사본을 두지 않기로 해서(101), 못 읽으면 숫자가 비거나 계산이 멈춤
  function taxFileCheck() {
    if (window.SF_TAX || !document.querySelector('script[src*="tax-rates.js"]')) return;
    var box = document.createElement('div');
    box.id = 'sf-tax-missing';
    box.style.cssText = 'margin:10px auto;max-width:1100px;padding:10px 14px;border-radius:8px;background:#fee2e2;color:#991b1b;font-size:13px;font-weight:600;line-height:1.5';
    box.textContent = '⚠️ 세율 파일(tax-rates.js)을 못 불러왔어요. 숫자가 비어 있거나 계산이 안 될 수 있어요 — Ctrl+F5로 새로고침해 주세요.';
    var bc = document.getElementById('sf-breadcrumb'), header = document.getElementById('sf-header'), at = bc || header;
    if (at && at.parentNode) at.parentNode.insertBefore(box, at.nextSibling); else document.body.insertBefore(box, document.body.firstChild);
  }

  // ---------- 5. 초기화 + 이벤트 ----------
  function init() {
    buildHeader();
    buildBreadcrumb();
    // (121) 내 메뉴 트리 — 왼쪽 세로 탭. 관리자 로그인일 때만 보임. 내용·저장 방식은 /sf-tree.js 맨 위 주석
    try { var stS = document.createElement('script'); stS.src = '/sf-tree.js?v=16'; document.body.appendChild(stS); } catch (e) {}
    try { taxFileCheck(); } catch (e) {}

    // 저장된 설정 불러오기
    var savedSize = '1';
    try {
      var savedDark = localStorage.getItem('sf-dark');
      if (savedDark === '1') applyDark(true);
      var s = localStorage.getItem('sf-fontsize');
      if (s) savedSize = s;
    } catch (e) {}

    // 글자크기 적용 (저장값 또는 기본). 콘텐츠 로딩 후 측정되도록 지연.
    setTimeout(function () { applyFontSize(savedSize); }, 300);

    // 금액 한글표기 (data-won 마커가 있는 페이지만 작동)
    initWonReadout();
    try { initFxHint(); } catch (e) {}

    // 차트 테마 연동: Chart.js가 늦게 로드되는 페이지도 있어 잠깐 동안 기다림
    if (!setupChartTheme()) {
      var chTries = 0;
      var chTimer = setInterval(function () {
        if (setupChartTheme() || ++chTries > 40) clearInterval(chTimer);
      }, 250);
    }
    // 넘치는 표 가로 스크롤
    setupTableOverflow();

    // 아이폰·아이패드: 입력칸(16px 미만 글씨)을 누르면 화면이 자동 확대되는 것 방지.
    // 손가락 두 개로 확대하는 건 iOS에서 계속 됨. 안드로이드·PC는 건드리지 않음.
    try {
      var ua = navigator.userAgent || '';
      var isIOS = /iPad|iPhone|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
      if (isIOS) {
        var vp = document.querySelector('meta[name="viewport"]');
        if (vp && !/maximum-scale/.test(vp.content)) vp.content = vp.content + ', maximum-scale=1';
      }
    } catch (e) {}

    // 다크모드 토글
    var darkBtn = document.getElementById('sf-dark-toggle');
    darkBtn.addEventListener('click', function () {
      var isDark = document.body.classList.contains('sf-dark');
      applyDark(!isDark);
      try { localStorage.setItem('sf-dark', !isDark ? '1' : '0'); } catch (e) {}
    });

    // 글자크기
    var sizeBtns = document.querySelectorAll('#sf-header .sf-fontsize button');
    sizeBtns.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var scale = btn.getAttribute('data-size');
        applyFontSize(scale);
        try { localStorage.setItem('sf-fontsize', scale); } catch (e) {}
      });
    });
  }

  // ---------- 6. 탭/필터 상태 저장·복원 (전역) ----------
  var SF_TP = 'sf-tp-';
  var TP_ATTRS = ['data-tab','data-f','data-filter','data-section','data-period','data-mode','data-sort'];
  var tpPath = location.pathname.replace(/\/$/,'') || '/';

  function tpSave(attr, val) {
    try { localStorage.setItem(SF_TP + tpPath + ':' + attr, val); } catch(e){}
  }
  function tpRestore() {
    TP_ATTRS.forEach(function(attr) {
      try {
        var saved = localStorage.getItem(SF_TP + tpPath + ':' + attr);
        if (!saved) return;
        var btn = document.querySelector('[' + attr + '="' + CSS.escape(saved) + '"]');
        if (btn && !btn.classList.contains('active')) btn.click();
      } catch(e){}
    });
  }

  // 이벤트 위임: 탭 클릭 시 저장
  document.addEventListener('click', function(e) {
    var btn = e.target.closest('button, [role="tab"], .tab-btn, .chart-tab, .ftab, .period-btn, .filter-btn, .mode-btn, .sort-btn, .weight-btn, .tab, .seg-btn');
    if (!btn) return;
    TP_ATTRS.forEach(function(attr) {
      var val = btn.getAttribute(attr);
      if (val) tpSave(attr, val);
    });
  });

  // select 드롭다운 상태 저장·복원 (id가 있는 select만)
  var SF_SEL = 'sf-sel-';
  // (151) 페이지가 자기 저장(sf-slots slGetState·margin-ratio mGetState)을 하면 드롭다운도 그 저장에 들어 있다 →
  //   여기서 따로 기억·복원하면 계좌·슬롯을 바꾼 뒤 새로고침 때 「마지막으로 손으로 고른 값」이 덮어씀
  //   (151: /margin-ratio/ 한 계좌 증권사를 우투로 바꾸면 새로고침마다 보던 계좌까지 우투로 바뀜).
  //   그런 페이지에선 data-sf-sel 붙은 드롭다운(저장에 안 들어가는 필터)만 여기서 기억한다.
  function selOwned(el) {
    return !!(window.slGetState || window.mGetState) && !el.hasAttribute('data-sf-sel');
  }
  function selSave(el) {
    if (!el.id || selOwned(el)) return;
    try { localStorage.setItem(SF_SEL + tpPath + ':' + el.id, el.value); } catch(e){}
  }
  function selRestore() {
    document.querySelectorAll('select[id]').forEach(function(sel) {
      // 모달/숨김 영역 안의 select 제외
      if (sel.closest('.modal, .modal-overlay, [style*="display:none"], [style*="display: none"]')) return;
      if (selOwned(sel)) return;
      try {
        var saved = localStorage.getItem(SF_SEL + tpPath + ':' + sel.id);
        if (saved && sel.querySelector('option[value="' + CSS.escape(saved) + '"]')) {
          sel.value = saved;
          sel.dispatchEvent(new Event('change', {bubbles:true}));
        }
      } catch(e){}
    });
  }
  document.addEventListener('change', function(e) {
    if (e.target.tagName === 'SELECT' && e.target.id) selSave(e.target);
  });

  // 복원은 페이지 스크립트 실행 후 (동적 탭 포함)
  function tpDelayedRestore() { setTimeout(function(){ tpRestore(); selRestore(); }, 200); }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function(){ init(); tpDelayedRestore(); });
  } else {
    init();
    tpDelayedRestore();
  }
})();

/* ── (141) 차트 선 켜고 끄기 — 모든 페이지 공통 ──────────────────────────
   1) 손으로 그린 SVG 차트: <svg> 바로 다음에 범례 <div class="lg"> 가 있으면 자동.
      범례 칸 <i style="background:색"> 의 색과 같은 stroke/fill 을 가진 선·점·글자를 묶어서 누르면 숨김/보임.
      색이 겹치거나 따로 묶고 싶으면 svg 안 요소와 범례 칸에 같은 data-series="이름" 을 달면 그걸 씀.
      묶을 게 없는 칸(설명 글 등)은 그대로 둠. 하나라도 끄면 범례 끝에 「모두 보이기」 생김.
   2) Chart.js 차트: 범례 누르면 끄고 켜기는 Chart.js 기본 기능 — 여기선 손가락 커서만 붙임.
   새로 그리는 차트도 위 규칙(svg + 바로 다음 .lg)만 지키면 따로 코드 필요 없음. 나중에 그린 차트는 자동으로 다시 훑음. */
(function () {
  var SKIP = /(^|\s)(g|t|h)(\s|$)/;                    // 눈금선·축 글자·기준선 class 는 안 건드림
  var cv = null;
  function norm(c) {
    if (!c || c === 'none' || c === 'transparent') return '';
    try {
      cv = cv || document.createElement('canvas').getContext('2d');
      cv.fillStyle = '#000'; cv.fillStyle = c; var a = cv.fillStyle;
      cv.fillStyle = '#fff'; cv.fillStyle = c;
      return a === cv.fillStyle ? a.toLowerCase() : '';   // 못 읽는 색이면 빈 값
    } catch (e) { return ''; }
  }
  function css() {
    if (document.getElementById('sf-lg-css')) return;
    var s = document.createElement('style'); s.id = 'sf-lg-css';
    s.textContent = '.sf-lg-on{cursor:pointer;user-select:none;-webkit-user-select:none;border-radius:4px;padding:1px 3px;margin:-1px -3px;transition:opacity .15s}'
      + '.sf-lg-on:hover{background:rgba(148,163,184,.18)}'
      + '.sf-lg-off{opacity:.35;text-decoration:line-through}'
      + '.sf-lg-all{cursor:pointer;font-size:11px;color:#2563eb;text-decoration:underline;margin-left:4px}'
      + '.sf-lg-tip{font-size:11px;color:#94a3b8;margin-left:2px}'
      + 'body.sf-dark .sf-lg-all{color:#93c5fd}body.sf-dark .sf-lg-tip{color:#71717a}';
    (document.head || document.documentElement).appendChild(s);
  }
  function bind(svg, lg) {
    if (svg.__sfLg) return; svg.__sfLg = 1;
    var els = Array.prototype.slice.call(svg.querySelectorAll('path,polyline,polygon,line,circle,rect,text,ellipse,g[data-series]'))
      .filter(function (el) { return !SKIP.test(el.getAttribute('class') || ''); });
    var items = [];
    Array.prototype.forEach.call(lg.children, function (sp) {
      var key = sp.getAttribute('data-series'), group;
      if (key) {
        group = els.filter(function (el) { return el.getAttribute('data-series') === key; });
      } else {
        var i = sp.querySelector('i');
        var col = i && norm(i.style.background || i.style.backgroundColor);
        if (!col) return;
        group = els.filter(function (el) {
          if (el.hasAttribute('data-series')) return false;
          return norm(el.getAttribute('stroke')) === col || norm(el.getAttribute('fill')) === col;
        });
      }
      if (!group.length) return;
      sp.classList.add('sf-lg-on'); sp.title = '눌러서 이 선 끄기·켜기';
      var it = { sp: sp, group: group, off: false };
      sp.addEventListener('click', function () { set(it, !it.off); upd(); });
      items.push(it);
    });
    if (!items.length) return;
    css();
    var all = document.createElement('span'); all.className = 'sf-lg-all'; all.textContent = '모두 보이기'; all.style.display = 'none';
    all.addEventListener('click', function () { items.forEach(function (it) { set(it, false); }); upd(); });
    var tip = document.createElement('span'); tip.className = 'sf-lg-tip'; tip.textContent = '· 범례를 누르면 선을 끄고 켬';
    lg.appendChild(tip); lg.appendChild(all);
    function set(it, off) {
      it.off = off; it.sp.classList.toggle('sf-lg-off', off);
      it.group.forEach(function (el) { el.style.display = off ? 'none' : ''; });
    }
    function upd() { var any = items.some(function (it) { return it.off; }); all.style.display = any ? '' : 'none'; tip.style.display = any ? 'none' : ''; }
  }
  function scan(root) {
    try {
      Array.prototype.forEach.call((root || document).querySelectorAll('svg'), function (svg) {
        if (svg.__sfLg) return;
        var lg = svg.nextElementSibling;
        if (lg && (lg.classList.contains('lg') || lg.hasAttribute('data-sf-legend'))) bind(svg, lg);
      });
    } catch (e) {}
  }
  function chartjs() {
    var C = window.Chart;
    if (!C || C.__sfLg || !C.defaults || !C.defaults.plugins || !C.defaults.plugins.legend) return;
    C.__sfLg = 1;
    var L = C.defaults.plugins.legend, oh = L.onHover, ol = L.onLeave;
    L.onHover = function (e) { try { e.native.target.style.cursor = 'pointer'; } catch (x) {} if (oh) return oh.apply(this, arguments); };
    L.onLeave = function (e) { try { e.native.target.style.cursor = ''; } catch (x) {} if (ol) return ol.apply(this, arguments); };
  }
  window.sfChartToggle = function (root) { scan(root); chartjs(); };   // 직접 다시 훑고 싶을 때
  function start() {
    scan(); chartjs();
    var t = null;
    try {
      new MutationObserver(function () { clearTimeout(t); t = setTimeout(function () { scan(); chartjs(); }, 300); })
        .observe(document.body, { childList: true, subtree: true });
    } catch (e) {}
  }
  chartjs();
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
