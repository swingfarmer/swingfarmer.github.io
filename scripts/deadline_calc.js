/* deadline_calc.js (172) — Firestore 백업 파일에서 다가오는 날짜만 뽑아 JSON 출력 (deadline_alert.py가 부름)
 * 규칙은 /sf-deadlines.js 한 곳. 문서에서 세 칸(증권 수수료·카드·통신)만 풀고 나머지(자산 기록 등)는 안 봄.
 * 사용: node scripts/deadline_calc.js 백업파일 2026-12-22 [레포 경로]   (node 12, 옛 문법)
 */
var fs = require('fs'), path = require('path'), vm = require('vm');
var root = process.argv[4] || path.join(__dirname, '..');
var ctx = {}; ctx.window = ctx; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(root, 'sf-deadlines.js'), 'utf8'), ctx, { filename: 'sf-deadlines.js' });
function val(v) {
  if (!v) return null;
  if ('mapValue' in v) { var o = {}, f = v.mapValue.fields || {}; Object.keys(f).forEach(function (k) { o[k] = val(f[k]); }); return o; }
  if ('arrayValue' in v) return (v.arrayValue.values || []).map(val);
  if ('integerValue' in v) return +v.integerValue;
  if ('nullValue' in v) return null;
  return v[Object.keys(v)[0]];
}
var f = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')).fields || {}, docs = {};
Object.keys(ctx.sfDeadlines.PAGES).forEach(function (k) { if (f[k]) docs[k] = val(f[k]); });
process.stdout.write(JSON.stringify(ctx.sfDeadlines(docs, process.argv[3])));
