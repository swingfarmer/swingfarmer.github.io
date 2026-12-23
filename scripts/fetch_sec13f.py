#!/usr/bin/env python3
"""
fetch_sec13f.py — (177) 미국 기관 보유 공시(13F) 모으기 → ~/sf-private/data/raw/13f/ (백테스트용, 사이트 표시 안 함)
소스: 미국 증권거래위원회 분기 파일(sec.gov Form 13F Data Sets, 2013-05~, 파일당 2~104MB). 저작권 없는 정부 자료.
  ※ 요청 머리에 이름·메일이 있어야 함 → 환경변수 SEC_UA (VM ~/.env_secrets에만, 레포에 안 둠). 1초에 1번만 요청.

누구를 남기나 (전부 다 두면 분기마다 수백만 줄)
  F 유명 투자자 — 지금 유명한 사람이라 「이긴 사람만 모은 것」. 이 결과만으로 결론 내지 말 것
  B 2013년 큰 기관 30곳 · C 2013년 집중 투자 기관 60곳(종목 10~100개, 10억 달러↑) — 결과를 모르는 채 첫 분기(2013-06-30)로 고름 = 비교 기준
  + 델타항공(CUSIP 247361702)을 가진 기관 전부
저장
  holdings.csv 고른 기관의 분기별 상위 50종목(옵션 뺌) / managers.csv 분기별 큰 기관 300곳 + 고른 기관 합계 / dal.csv 델타 보유 전부(옵션도, putcall 칸) / panel.json 고른 기관
  filed = 공개된 날. 따라 사기 백테스트는 반드시 filed 다음 거래일부터. 금액은 달러로 통일(2023-01-03 전 공시는 천 달러라 ×1000)
  unit: 회사가 단위를 잘못 적은 것 같으면(평균 주가 5,000달러↑·0.2달러↓) 고치고 표시

쓰는 법(VM)
  python3 scripts/fetch_sec13f.py --probe        # 열리는지 + 작은 파일 하나 읽어 보기(저장 안 함)
  nohup nice -n 19 python3 -u scripts/fetch_sec13f.py > ~/logs/sec13f_full.log 2>&1 &   # 전부. 끊겨도 다시 돌리면 받은 분기는 건너뜀
  python3 scripts/fetch_sec13f.py --limit 2      # 새 분기 2개까지만
  nohup nice -n 19 python3 -u scripts/fetch_sec13f.py --prices > ~/logs/sec13f_px.log 2>&1 &   # 종목별 분기 말 주가 → prices.csv
      고른 기관이 한 번이라도 상위 50에 담은 종목 + SPY. 주가 = 모든 기관이 적은 금액÷주수의 가운데값(상장폐지 종목도 그때까지 나옴, 배당 없음).
      n = 그 종목을 신고한 공시 수(178부터, 전엔 줄 수·401에서 자름). 처음부터 다시 받으려면 --prices --redo
      shares = 신고된 주식 수 합 — 주가가 1/n이 되고 주식 수가 n배면 액면분할
한 분기씩 받아 읽고 바로 지움(디스크·램 1GB). 끝나면 한 번에 합쳐 sf-private에 push.
"""
import array, collections, os, sys, re, csv, io, json, time, heapq, zipfile, argparse, datetime, subprocess, urllib.request, urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from priv_git import pull_rebase

SITE = os.environ.get('SEC_SITE', 'https://www.sec.gov')
PAGE = '/data-research/sec-markets-data/form-13f-data-sets'
PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
REL = 'data/raw/13f'
WORK = os.path.expanduser(os.environ.get('SF_13F_DIR', '~/sf_state/sec13f'))
DAL = '247361702'
BASE_FILE = '2013q3_form13f.zip'      # 2013-06-30 보유 = B·C를 고르는 분기
TOP_POS, TOP_MGR, N_BIG, N_CONC = 50, 300, 30, 60
UNIT_DAY = '2023-01-03'
# 유명 투자자: CIK → (이름, 이름에 들어 있어야 할 글자) — 글자가 다르면 로그에 ⚠
FAMOUS = {
    1067983: ('버크셔(버핏)', 'BERKSHIRE'), 1336528: ('퍼싱스퀘어(애크먼)', 'PERSHING'), 1040273: ('서드포인트(로브)', 'THIRD POINT'),
    1061768: ('바우포스트(클라먼)', 'BAUPOST'), 1536411: ('듀케인(드러켄밀러)', 'DUQUESNE'), 1656456: ('아팔루사(테퍼)', 'APPALOOSA'),
    1006438: ('아팔루사 옛 법인', 'APPALOOSA'), 1029160: ('소로스', 'SOROS'), 1079114: ('그린라이트(아인혼)', 'GREENLIGHT'),
    1649339: ('사이언(버리)', 'SCION'), 1350694: ('브리지워터(달리오)', 'BRIDGEWATER'), 1037389: ('르네상스', 'RENAISSANCE'),
    1167483: ('타이거글로벌', 'TIGER GLOBAL'), 921669: ('아이칸', 'ICAHN'),
}
csv.field_size_limit(10_000_000)
MON = {m: i + 1 for i, m in enumerate('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split())}
_last = [0.0]


def die(msg):
    print('❌ ' + msg); sys.exit(1)


def req(url, path=None):
    """path가 있으면 파일로(조금씩), 없으면 글로. 3번까지."""
    err = None
    for k in range(3):
        wait = 1.0 - (time.time() - _last[0])
        if wait > 0: time.sleep(wait)
        _last[0] = time.time()
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': os.environ['SEC_UA'], 'Accept-Encoding': 'identity'}), timeout=60)
            with r:
                if path is None: return r.read().decode('utf-8', 'replace')
                size = int(r.headers.get('Content-Length') or 0); got = 0
                with open(path, 'wb') as f:
                    while True:
                        b = r.read(1 << 18)
                        if not b: break
                        f.write(b); got += len(b)
                if size and got != size: raise IOError('덜 받음 %d/%d' % (got, size))
                return got
        except urllib.error.HTTPError as e:
            err = 'HTTP %d' % e.code
            if e.code in (403, 404): break        # 막힘·없음은 다시 해도 같음
        except Exception as e:
            err = '%s: %s' % (type(e).__name__, e)
        time.sleep(5 * (k + 1))
    raise IOError(err or '실패')


def order(name):
    m = re.match(r'(\d{4})q(\d)', name)
    if m: return (int(m.group(1)), int(m.group(2)) * 3 - 2)
    m = re.match(r'\d\d([a-z]{3})(\d{4})-', name)
    return (int(m.group(2)), MON[m.group(1).upper()]) if m else (9999, 0)


def links():
    h = req(SITE + PAGE); d = {}
    for u in re.findall(r'href="([^"]+?form13f[^"/]*\.zip)"', h, re.I):
        d[u.rsplit('/', 1)[1].lower()] = u if u.startswith('http') else SITE + u
    return [(n, d[n]) for n in sorted(d, key=order)]


def dt(s):   # 14-NOV-2013 → 2013-11-14
    p = (s or '').strip().upper().split('-')
    try: return '%s-%02d-%s' % (p[2], MON[p[1]], p[0].zfill(2))
    except (IndexError, KeyError): return ''


def rows(z, table):
    n = [x for x in z.namelist() if x.upper().endswith(table + '.TSV')]
    if not n: raise ValueError(table + '.tsv 없음')
    with z.open(n[0]) as f:
        rd = csv.reader(io.TextIOWrapper(f, 'utf-8', 'replace', newline=''), delimiter='\t', quoting=csv.QUOTE_NONE)
        head = [c.strip().upper() for c in next(rd)]
        yield head
        for r in rd: yield r


def cols(it, *names):
    head = next(it); miss = [n for n in names if n not in head]
    if miss: raise ValueError('칸 없음: ' + ', '.join(miss))
    return [head.index(n) for n in names]


def num(s):
    try: return float(s)
    except ValueError: return 0.0


def filings(z):
    """accession → dict. 보유 내역이 있는 13F-HR·13F-HR/A만"""
    it = rows(z, 'SUBMISSION'); a, fd, ty, ck, pe = cols(it, 'ACCESSION_NUMBER', 'FILING_DATE', 'SUBMISSIONTYPE', 'CIK', 'PERIODOFREPORT'); F = {}
    for r in it:
        if len(r) > max(a, fd, ty, ck, pe) and r[ty].startswith('13F-HR'):
            F[r[a]] = {'filed': dt(r[fd]), 'form': r[ty], 'cik': int(r[ck] or 0), 'period': dt(r[pe]), 'name': '', 'amend': '', 'v': 0.0, 'px_v': 0.0, 'px_n': 0.0, 'n': 0}
    it = rows(z, 'COVERPAGE'); a, nm, am = cols(it, 'ACCESSION_NUMBER', 'FILINGMANAGER_NAME', 'AMENDMENTTYPE')
    for r in it:
        if len(r) > max(a, nm) and r[a] in F: F[r[a]]['name'] = r[nm].strip(); F[r[a]]['amend'] = r[am].strip() if len(r) > am else ''
    return F


def scan(z, F, want):
    """INFOTABLE 한 번 훑기 → 기관 합계(F에), want(cik 모음)의 종목별 보유, 델타 줄"""
    it = rows(z, 'INFOTABLE'); H, D, N, n = {}, [], {}, 0   # N = 종목 이름은 한 번만(램)
    a, isu, cl, cu, va, sh, st, pc = cols(it, 'ACCESSION_NUMBER', 'NAMEOFISSUER', 'TITLEOFCLASS', 'CUSIP', 'VALUE', 'SSHPRNAMT', 'SSHPRNAMTTYPE', 'PUTCALL')
    for r in it:
        n += 1
        if len(r) <= pc: continue
        f = F.get(r[a])
        if f is None: continue
        v, s, c, opt = num(r[va]), num(r[sh]), r[cu].strip().upper().zfill(9), r[pc].strip()
        if not opt:
            f['v'] += v; f['n'] += 1
            if r[st].strip().upper() == 'SH' and s > 0: f['px_v'] += v; f['px_n'] += s
            if f['cik'] in want:
                c = N.setdefault(c, (c, r[isu].strip(), r[cl].strip()))[0]; h = H.setdefault(r[a], {}); x = h.get(c)
                if x is None: h[c] = [v, s]
                else: x[0] += v; x[1] += s
        if c == DAL: D.append((r[a], v, s, opt))
    for f in F.values():
        u = 1000.0 if f['filed'] < UNIT_DAY else 1.0; f['fix'] = ''
        px = f['px_v'] * u / f['px_n'] if f['px_n'] else 0
        if px > 5000: u /= 1000; f['fix'] = '/1000'
        elif 0 < px < 0.2: u *= 1000; f['fix'] = 'x1000'
        f['u'] = u; f['px'] = px * (0.001 if f['fix'] == '/1000' else 1000 if f['fix'] else 1); f['usd'] = f['v'] * u
    return H, D, n, N


def choose(F):
    """첫 분기로 B·C 고르기 — 원본 공시만, 단위 고친 곳은 뺌"""
    best = {}
    for f in F.values():
        if f['period'] == '2013-06-30' and f['form'] == '13F-HR' and not f['fix'] and f['cik'] not in FAMOUS and f['usd'] > best.get(f['cik'], {'usd': 0})['usd']: best[f['cik']] = f
    L = sorted(best.values(), key=lambda f: -f['usd'])
    B = L[:N_BIG]; bs = {f['cik'] for f in B}
    C = [f for f in L if 10 <= f['n'] <= 100 and f['usd'] >= 1e9 and f['cik'] not in bs][:N_CONC]
    mk = lambda X: {str(f['cik']): {'name': f['name'], 'usd_2013q2': round(f['usd']), 'n': f['n']} for f in X}
    return {'note': 'F 유명(지금 기준 — 이긴 사람만 모은 것) / B 2013-06-30 큰 기관 / C 2013-06-30 집중 투자(종목 10~100, 10억 달러↑)', 'F': {str(k): {'name': v[0]} for k, v in FAMOUS.items()}, 'B': mk(B), 'C': mk(C)}


def process(path, name, panel):
    with zipfile.ZipFile(path) as z:
        F = filings(z)
        if panel is None:
            if name != BASE_FILE: die('첫 분기(' + BASE_FILE + ')부터 받아야 비교 기관을 고를 수 있음')
            scan(z, F, set()); panel = choose(F)
            if len(panel['B']) < N_BIG * 0.8 or len(panel['C']) < N_CONC * 0.5: die('첫 분기에서 고른 기관이 너무 적음 (B %d · C %d) — 자료 모양 확인 필요' % (len(panel['B']), len(panel['C'])))
            F = filings(z)
        want = {int(c) for g in 'FBC' for c in panel[g]}
        H, D, n, N = scan(z, F, want)
    part = os.path.join(WORK, name[:-4]); big = {k for k, _ in heapq.nlargest(TOP_MGR, F.items(), key=lambda x: x[1]['usd'])}
    for k, f in F.items():
        e = FAMOUS.get(f['cik'])
        if e and e[1] not in f['name'].upper(): print('  ⚠ CIK %d 이름이 다름: %s (기대 %s)' % (f['cik'], f['name'], e[1]))
    def out(kind, head, it):
        with open(part + '.' + kind + '.tmp', 'w', encoding='utf-8', newline='') as fp:
            w = csv.writer(fp); w.writerow(head); c = 0
            for r in it: w.writerow(r); c += 1
        os.replace(part + '.' + kind + '.tmp', part + '.' + kind + '.csv'); return c
    w4 = lambda a, b: round(a / b * 100, 4) if b else ''
    def hold():
        for k, h in H.items():
            f = F[k]
            for i, (c, x) in enumerate(heapq.nlargest(TOP_POS, h.items(), key=lambda t: t[1][0])):
                yield [f['period'], f['filed'], f['cik'], k, f['form'], f['amend'], i + 1, c, N[c][1], N[c][2], round(x[0] * f['u']), round(x[1]), w4(x[0], f['v'])]
    nd = out('dal', ['period', 'filed', 'cik', 'name', 'form', 'amend', 'accession', 'usd', 'shares', 'putcall', 'weight_pct', 'unit'],
             ([F[k]['period'], F[k]['filed'], F[k]['cik'], F[k]['name'], F[k]['form'], F[k]['amend'], k, round(v * F[k]['u']), round(s), o, w4(v, F[k]['v']), F[k]['fix']] for k, v, s, o in D))
    nm = out('managers', ['period', 'filed', 'cik', 'name', 'form', 'amend', 'accession', 'usd', 'n', 'avg_px', 'unit'],
             ([f['period'], f['filed'], f['cik'], f['name'], f['form'], f['amend'], k, round(f['usd']), f['n'], round(f['px'], 2), f['fix']] for k, f in F.items() if k in big or f['cik'] in want))
    nh = out('holdings', ['period', 'filed', 'cik', 'accession', 'form', 'amend', 'rank', 'cusip', 'issuer', 'class', 'usd', 'shares', 'weight_pct'], hold())   # 마지막에 써야 「끝난 분기」 표시가 됨
    print('  공시 %d · 보유 %s줄 읽음 → 고른 기관 %d곳 %d줄 · 큰 기관 %d · 델타 %d · 단위 고침 %d' % (len(F), format(n, ','), len({F[k]['cik'] for k in H}), nh, nm, nd, sum(1 for f in F.values() if f['fix'])))
    return panel


def put(P, c, k):
    # (178) 한 공시 = 값 하나. 전엔 줄마다 넣어서, 한 기관이 수백 줄로 나눠 적은 분기(2023-09·12)에 그 기관의 틀린 값이 가운데값이 됐음
    p = P.setdefault(c, array.array('f'))
    if len(p) < 2001: p.append(k[1] / k[2])


def scan_prices(path, name, want):
    with zipfile.ZipFile(path) as z:
        F = filings(z); main = collections.Counter(f['period'] for f in F.values()).most_common(1)[0][0]
        A = {k: (1000.0 if f['filed'] < UNIT_DAY else 1.0) for k, f in F.items() if f['period'] == main and f['form'] == '13F-HR'}
        it = rows(z, 'INFOTABLE'); a, cu, va, sh, st, pc = cols(it, 'ACCESSION_NUMBER', 'CUSIP', 'VALUE', 'SSHPRNAMT', 'SSHPRNAMTTYPE', 'PUTCALL'); P = {}; S = collections.Counter(); C = {}   # C = 종목별 지금 읽는 공시 [공시번호, 금액, 주식 수]
        for r in it:
            if len(r) <= pc or r[pc].strip() or r[st].strip().upper() != 'SH': continue
            c = r[cu].strip().upper().zfill(9)
            if c not in want or r[a] not in A: continue
            s = num(r[sh]); v = num(r[va]) * A[r[a]]
            if s < 100 or v <= 0: continue
            S[c] += s; k = C.get(c)
            if k and k[0] == r[a]: k[1] += v; k[2] += s; continue
            if k: put(P, c, k)
            C[c] = [r[a], v, s]
        for c, k in C.items(): put(P, c, k)
    part = os.path.join(WORK, name[:-4] + '.px.csv')
    with open(part + '.tmp', 'w', encoding='utf-8', newline='') as fp:
        w = csv.writer(fp); w.writerow(['period', 'cusip', 'px', 'n', 'shares'])
        for c in sorted(P): p = sorted(P[c]); w.writerow([main, c, '%.6g' % p[len(p) // 2], len(p), round(S[c])])
    os.replace(part + '.tmp', part); print('  %s · 종목 %d / %d' % (main, len(P), len(want)))


def run_prices(L, tmp, push, limit):
    h = os.path.join(PRIV, REL, 'holdings.csv')
    if not os.path.exists(h): die('holdings.csv가 없음 — 먼저 전체 받기')
    want = {r['cusip'] for r in csv.DictReader(open(h, encoding='utf-8'))} | {DAL, '78462F103'}
    pt = lambda n: os.path.join(WORK, n[:-4] + '.px.csv'); todo = [x for x in L if not os.path.exists(pt(x[0]))]; bad = 0
    if limit: todo = todo[:limit]
    print('종목 %d개 · 받을 분기 %d개' % (len(want), len(todo)))
    for i, (n, u) in enumerate(todo):
        try: b = req(u, tmp); print('[%d/%d] %s %.0fMB' % (i + 1, len(todo), n, b / 1e6)); scan_prices(tmp, n, want); bad = 0
        except (IOError, ValueError, zipfile.BadZipFile) as e:
            bad += 1; print('  ❌ %s: %s' % (n, e))
            if bad >= 3: print('3번 이어서 실패 — 멈춤. 다시 돌리면 이어서 함'); break
        finally:
            if os.path.exists(tmp): os.remove(tmp)
    ok = [n for n, _ in L if os.path.exists(pt(n))]
    if ok:
        d = os.path.join(PRIV, REL, 'prices.csv'); k = 0
        with open(d + '.tmp', 'w', encoding='utf-8', newline='') as o:
            for i, n in enumerate(ok):
                with open(pt(n), encoding='utf-8', newline='') as f:
                    q = f.readline(); o.write(q if i == 0 else '')
                    for l in f: o.write(l); k += 1
        os.replace(d + '.tmp', d); print('  prices.csv %s줄 %.1fMB' % (format(k, ','), os.path.getsize(d) / 1e6))
        if push: commit('auto: 미국 13F 종목별 분기 말 주가 %d분기 %s' % (len(ok), datetime.date.today()))
    print('끝: %d/%d분기' % (len(ok), len(L)) + (' ✅ 전부' if len(ok) == len(L) else ''))


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def commit(msg):
    git('add', REL)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local', 'commit', '-q', '-m', msg)
    if r.returncode: print('바뀐 것 없음 — push 안 함' if 'nothing' in r.stdout else '❌ commit 실패: ' + (r.stderr or r.stdout).strip()[-300:]); return
    for _ in range(2):
        pull_rebase(git); r = git('push', '-q', 'origin', 'HEAD:main')
        if not r.returncode: print('✅ sf-private push: ' + git('log', '--oneline', '-1').stdout.strip()); return
    print('❌ push 실패: ' + r.stderr.strip()[-300:])


def merge(names, panel, push):
    dst = os.path.join(PRIV, REL); os.makedirs(dst, exist_ok=True)
    for kind in ('holdings', 'managers', 'dal'):
        n = 0; tmp = os.path.join(dst, kind + '.csv.tmp')
        with open(tmp, 'w', encoding='utf-8', newline='') as o:
            for i, nm in enumerate(names):
                with open(os.path.join(WORK, nm[:-4] + '.' + kind + '.csv'), encoding='utf-8', newline='') as f:
                    h = f.readline()
                    if i == 0: o.write(h)
                    for l in f: o.write(l); n += 1
        os.replace(tmp, os.path.join(dst, kind + '.csv')); print('  %s.csv %s줄 %.1fMB' % (kind, format(n, ','), os.path.getsize(os.path.join(dst, kind + '.csv')) / 1e6))
    with open(os.path.join(dst, 'panel.json'), 'w', encoding='utf-8') as f: json.dump(dict(panel, files=names, updated=str(datetime.date.today())), f, ensure_ascii=False, indent=1)
    if not push: print('--no-push — 파일만'); return
    commit('auto: 미국 13F 보유 공시 %d분기 %s' % (len(names), datetime.date.today()))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--probe', action='store_true'); ap.add_argument('--limit', type=int, default=0); ap.add_argument('--no-push', action='store_true'); ap.add_argument('--prices', action='store_true'); ap.add_argument('--redo', action='store_true', help='--prices와 같이: 이미 받은 분기도 처음부터 다시'); A = ap.parse_args()
    if '@' not in os.environ.get('SEC_UA', ''): die('SEC_UA가 없음 — . ~/.env_secrets 먼저 (이름 + 메일)')
    try: L = links()
    except IOError as e: die('목록 페이지를 못 엶: %s — 403이면 이 서버에서 막힌 것' % e)
    if not L: die('목록 페이지는 열렸는데 zip 주소가 없음 — 페이지 모양이 바뀐 듯')
    print('분기 파일 %d개: %s ~ %s' % (len(L), L[0][0], L[-1][0])); os.makedirs(WORK, exist_ok=True); tmp = os.path.join(WORK, '_down.zip')
    if A.probe:
        n, u = L[0]; t = time.time(); b = req(u, tmp); print('%s %.1fMB 받음 (%.0f초)' % (n, b / 1e6, time.time() - t))
        with zipfile.ZipFile(tmp) as z:
            F = filings(z); _, D, k, _ = scan(z, F, set())
        os.remove(tmp); top = sorted(F.values(), key=lambda f: -f['usd'])[:5]
        print('공시 %d · 보유 %s줄 · 델타 %d줄' % (len(F), format(k, ','), len(D)))
        for f in top: print('  %s | %s 보유 | %s 공개 | %.1f억 달러 | 평균 주가 %.0f달러 %s' % (f['name'][:40], f['period'], f['filed'], f['usd'] / 1e8, f['px'], f['fix']))
        print('✅ 열림 — 전체 받기 해도 됨'); return
    L = [x for x in L if order(x[0]) >= order(BASE_FILE)]      # 2013q2는 시범 제출 몇 곳뿐이라 뺌
    if A.prices:
        if A.redo:
            for n, _ in L:
                f = os.path.join(WORK, n[:-4] + '.px.csv')
                if os.path.exists(f): os.remove(f)
        run_prices(L, tmp, not A.no_push, A.limit); return
    pf = os.path.join(WORK, 'panel.json'); panel = json.load(open(pf, encoding='utf-8')) if os.path.exists(pf) else None
    done = lambda n: os.path.exists(os.path.join(WORK, n[:-4] + '.holdings.csv')); todo = [x for x in L if not done(x[0])]
    if panel is None: todo = L
    if A.limit: todo = todo[:A.limit]
    print('받을 분기 %d개 (이미 받음 %d)' % (len(todo), len(L) - len([x for x in L if not done(x[0])]))); bad = 0
    for i, (n, u) in enumerate(todo):
        t = time.time()
        try:
            b = req(u, tmp); print('[%d/%d] %s %.0fMB' % (i + 1, len(todo), n, b / 1e6)); p = process(tmp, n, panel)
            if panel is None:
                panel = p; json.dump(panel, open(pf, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print('  비교 기관 고름: B %d · C %d' % (len(panel['B']), len(panel['C'])))
            bad = 0; print('  %.0f초' % (time.time() - t))
        except (IOError, ValueError, zipfile.BadZipFile) as e:
            bad += 1; print('  ❌ %s: %s' % (n, e))
            if panel is None: die('첫 분기를 못 읽어서 멈춤 — 다시 돌리면 이어서 함')
            if bad >= 3: print('3번 이어서 실패 — 멈춤. 다시 돌리면 이어서 함'); break
        finally:
            if os.path.exists(tmp): os.remove(tmp)
    ok = [n for n, _ in L if done(n)]; miss = [n for n, _ in L if not done(n)]
    if ok: merge(ok, panel, not A.no_push)
    print('끝: %d/%d분기' % (len(ok), len(L)) + (' — 남은 것: ' + ', '.join(miss[:6]) + (' …' if len(miss) > 6 else '') if miss else ' ✅ 전부'))


if __name__ == '__main__':
    main()
