/* (171) 지난해 연간 수익률·연중 최대 낙폭 — data/market_history.json(2025~ 일별 종가)에서 계산.
   쓰는 곳: /correlation/ · /crash-history/ 연도별 표. 해가 끝나면 1월에 저절로 한 줄 늘어남(예전엔 매년 손으로 넣음).
   sfYearly(마지막으로 적어 둔 해, ['KS11','GSPC',…]) → Promise<[{year, KS11:{ret, mdd}, …}, …]>  (소수 첫째 자리 %)
   - 끝난 해만, 모든 지표가 12/28 뒤 종가까지 있을 때만 넣음. ret = 전년 마지막 종가 → 그해 마지막 종가, mdd = 그해 안 고점 → 저점(종가) */
window.sfYearly = function (after, keys) {
  return fetch('/data/market_history.json').then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (h) {
    var out = [], now = +sfDate().slice(0, 4);
    for (var y = after + 1; y < now; y++) {
      var row = { year: y }, ok = keys.every(function (k) {
        var base = null, last = null, peak = 0, mdd = 0;
        h.forEach(function (r) {
          var v = r[k]; if (!v) return;
          var ry = +r.date.slice(0, 4);
          if (ry < y) base = v;
          else if (ry === y) { last = r; peak = Math.max(peak, v); mdd = Math.min(mdd, v / peak - 1); }
        });
        if (!base || !last || last.date.slice(5) < '12-28') return false;
        row[k] = { ret: Math.round((last[k] / base - 1) * 1000) / 10, mdd: Math.round(mdd * 1000) / 10 };
        return true;
      });
      if (!ok) break;
      out.push(row);
    }
    return out;
  });
};
