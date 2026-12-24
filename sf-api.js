/* sf-api.js v1 (183) — VM 서버(swingfarmer.duckdns.org)를 부를 때 로그인 증표(토큰)를 저절로 붙임
   서버가 읽기까지 전부 관리자만 받게 잠겼으므로, 서버를 부르는 페이지는 head에서 /sf-fmt.js 바로 앞에 이 파일을 넣는다.
   페이지 코드는 그냥 fetch(주소)로 쓰면 된다. 이미 Authorization을 붙인 호출은 건드리지 않는다.
   로그인 전이면 로그인될 때까지 기다렸다가 부른다. 로그인 모듈이 15초 안에 안 오면 증표 없이 불러 401이 난다. */
(function () {
  if (window.sfApiReady) return;
  window.sfApiReady = true;
  var API = 'https://swingfarmer.duckdns.org/', raw = window.fetch.bind(window), wait = null;

  function user() {
    if (window._sfAuth && window._sfAuth.currentUser) return Promise.resolve(window._sfAuth.currentUser);
    if (wait) return wait;
    wait = new Promise(function (res) {
      var t0 = Date.now();
      (function look() {
        var a = window._sfAuth;
        if (a && a.onAuthStateChanged) {
          var off = a.onAuthStateChanged(function (u) { if (u) { res(u); setTimeout(function () { off(); }, 0); } });
          return;
        }
        if (Date.now() - t0 > 15000) { res(null); return; }
        setTimeout(look, 50);
      })();
    });
    wait.then(function () { wait = null; });
    return wait;
  }

  window.fetch = function (input, init) {
    var url = typeof input === 'string' ? input : String((input && (input.url || input.href)) || input);
    if (url.indexOf(API) !== 0) return raw(input, init);
    var h = new Headers((init && init.headers) || (input && typeof input === 'object' && input.headers) || undefined);
    if (h.has('Authorization')) return raw(input, init);
    function go(token) {
      if (token) h.set('Authorization', 'Bearer ' + token);
      return raw(input, Object.assign({}, init, { headers: h }));
    }
    return user().then(function (u) {
      if (!u) return go(null);
      return u.getIdToken().then(go).then(function (r) {
        // 401 = 증표 확인 실패(만료 직전 등) → 새 증표로 한 번만 다시
        return r.status === 401 ? u.getIdToken(true).then(go) : r;
      });
    });
  };
})();
