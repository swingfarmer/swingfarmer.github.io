#!/usr/bin/env python3
"""
(178) 관심 종목 실적 발표일 → sf-private data/live/earnings_dates.json (쓰는 곳: /schedule/ 일정표)
================================================================================================
- 따로 크론 없음: 평일 19:10 dart_alert.py --digest 가 끝에 부름. 종목은 공시 알림과 같음(watch.json + 공시만 볼 종목 + /today/ ⭐).
- 확정 = 회사가 낸 「결산실적공시예고」 또는 실적 발표용 「기업설명회(IR)개최」 공시에 적힌 날짜.
  예상 = 지난해 같은 분기 잠정실적을 낸 날 + 364일(같은 요일, 휴일이면 다음 평일). 발표 = 실제로 잠정실적을 낸 날.
- 한 분기에 두 번 내는 회사(삼성전자 잠정·본발표 등)는 5일 넘게 떨어져 있으면 둘로 봄.
- 영업이익이 없는 공시(수주만 낸 것)는 빼고, 4분기에 「손익구조 변동」만 내면 그날, 잠정실적을 아예 안 내면 정기보고서 낸 날(「보고서」)로 봄.
- 바뀐 게 있을 때만 파일을 쓰고 push. 매번 도는지는 ~/sf_state/earnings_dates.json(헬스체크)으로 봄.

  python3 scripts/fetch_earnings_dates.py            # 받고 저장·push
  python3 scripts/fetch_earnings_dates.py --probe    # 화면만
"""
import os, sys, re, json, time, argparse
from datetime import datetime, timedelta, date
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dart_alert as DA

REL = 'data/live/earnings_dates.json'
OUT = os.path.join(DA.PRIV, REL)
STATE = os.path.join(DA.STATE, 'earnings_dates.json')
BACK = 480                      # 지난해 같은 분기까지 보이게
OFF = {'2027-01-01', '2027-02-08', '2027-02-09', '2027-03-01', '2027-05-05', '2027-05-13', '2027-08-16', '2027-10-04', '2027-10-11'}   # 예상일이 휴일에 걸릴 때만 씀(틀려도 확정 공시가 나오면 바뀜)
PRELIM = re.compile(r'영업\(잠정\)실적')
SKIP = re.compile(r'자회사|전망|기재정정|첨부정정|정정')
D_RX = re.compile(r'(20\d\d)\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})')
T_RX = re.compile(r'(?<!\d)([01]?\d|2[0-3])\s*[:시]\s*([0-5]\d)?')


def ymd(s): return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def quarter(d):
    """발표일 → (연도, 분기). 1~3월 = 전년 4분기"""
    q = (d.month - 1) // 3
    return (d.year - 1, 4) if q == 0 else (d.year, q)


def in_season(d, more=0):
    y, q = quarter(d); end = date(y + 1, 1, 1) if q == 4 else date(y, q * 3 + 1, 1)
    return (d - end).days <= (80 if q == 4 else 55) + more


def step(q, n=1):
    k = q[0] * 4 + q[1] - 1 + n; return (k // 4, k % 4 + 1)


def biz(d):
    while d.weekday() > 4 or d.isoformat() in OFF: d += timedelta(days=1)
    return d


def fetch(corp, bgn, end, ty='I'):
    """I = 거래소 공시, A = 정기보고서"""
    rows, page = [], 1
    while page <= 10:
        d = json.loads(DA.http('list.json', corp_code=corp, bgn_de=bgn, end_de=end, pblntf_ty=ty, page_no=page, page_count=100).decode('utf-8'))
        if d.get('status') == '013': break
        if d.get('status') != '000': raise RuntimeError('DART %s %s' % (d.get('status'), d.get('message', '')))
        rows += d.get('list') or []
        if page >= int(d.get('total_page') or 1): break
        page += 1; time.sleep(0.15)
    return rows


def has(no, docs):
    """잠정실적 원문에 숫자가 있는 항목 — 'O' 영업이익 · 'N' 순이익. 못 읽으면 '?' """
    k = 'e:' + no
    if k not in docs:
        rows = DA.doc_rows(no); names = [x[0] for x in DA.parse_earnings(rows)] if rows else None; time.sleep(0.15)
        docs[k] = '?' if names is None else ''.join(c for c, n in (('O', '영업이익'), ('N', '당기순이익')) if n in names)
    return docs[k]


def clusters(rows, docs):
    """{분기: [[날짜, 연결인지, 접수번호], …]} — 5일 안쪽은 한 번으로(첫날)"""
    out = {}
    for r in sorted(rows, key=lambda r: r['rcept_no']):
        t = DA.norm(r.get('report_nm')); fix = '정정' in t
        if not PRELIM.search(t) or re.search(r'자회사|전망', t): continue
        d = ymd(r['rcept_dt'])
        if not in_season(d): continue
        g = out.setdefault(quarter(d), []); near = g and (d - g[-1][0]).days < 5
        if fix:         # 정정은 보통 뺌. 매출·영업이익만 먼저 내고 순이익까지 든 전체 실적을 정정으로 내는 회사(셀트리온)만 본발표로
            if g and not near and 'N' in has(r['rcept_no'], docs) and 'N' not in has(g[-1][2], docs) and has(g[-1][2], docs) != '?': g.append([d, '연결' in t, r['rcept_no']])
            continue
        if near: g[-1][1] = g[-1][1] or '연결' in t; continue
        g.append([d, '연결' in t, r['rcept_no']])
    for q, g in out.items():                    # 둘 이상이면 영업이익이 없는 것(현대건설 1월 수주 실적)은 뺌
        if len(g) > 1:
            k = [x for x in g if has(x[2], docs) == '?' or 'O' in has(x[2], docs)]
            if k: g[:] = k
    for r in sorted(rows, key=lambda r: r['rcept_no']):     # 4분기에 잠정실적 대신 「손익구조 30% 변동」만 내는 회사(두산에너빌리티 등)
        t = DA.norm(r.get('report_nm')); d = ymd(r['rcept_dt']); q = quarter(d)
        if '손익구조' in t and not SKIP.search(t) and q[1] == 4 and in_season(d) and not out.get(q): out[q] = [[d, True, r['rcept_no']]]
    return {q: g for q, g in out.items() if g}


def reports(C, corp, now, today):
    """잠정실적을 안 내는 분기는 정기보고서를 낸 날로(HMM 등). 부른 뒤 C에 더해짐 → 더한 분기들"""
    want = [step(now, i) for i in range(-4, 0)]; add = set()
    if all(C.get(q) for q in want): return add
    for r in sorted(fetch(corp, (today - timedelta(days=BACK)).strftime('%Y%m%d'), today.strftime('%Y%m%d'), 'A'), key=lambda r: r['rcept_no']):
        t = DA.norm(r.get('report_nm')); d = ymd(r['rcept_dt']); q = quarter(d)
        if re.match(r'(분기|반기|사업)보고서', t) and in_season(d, 15) and not C.get(q): C[q] = [[d, True, r['rcept_no']]]; add.add(q)
    return add


def labels(g):
    if len(g) < 2: return [''] * len(g)
    if not g[0][1] and g[-1][1]: return ['별도'] + ['연결'] * (len(g) - 1)
    return ['잠정'] + ['본발표'] * (len(g) - 1)


def read_notice(no, title):
    """공시 원문 → {'d': 날짜, 't': 시각} / 실적 발표용이 아니면 {}"""
    rows = DA.doc_rows(no); t = DA.norm(title)
    if '결산실적공시예고' in t:
        for r in rows:
            s = ' '.join(r); m = D_RX.search(s)
            if m and '예정' in DA.norm(s): return {'d': '%s-%02d-%02d' % (m[1], int(m[2]), int(m[3])), 't': '', 'k': '예고'}
        return {}
    why = ' '.join(' '.join(r) for r in rows if re.search(r'목적|주요내용', DA.norm(' '.join(r))))
    if not re.search(r'실적|결산|[Ee]arning', why): return {}
    for r in rows:                              # 「1. 일시 및 장소」 칸의 첫 날짜만(뒤쪽 개최확정일·게재일시는 안 봄)
        s = ' '.join(r)
        if re.search(r'대상자|실시목적', DA.norm(s)): break
        m = D_RX.search(s)
        if m:
            h = T_RX.search(s[m.end():])
            return {'d': '%s-%02d-%02d' % (m[1], int(m[2]), int(m[3])), 't': '%02d:%s' % (int(h[1]), h[2] or '00') if h else '', 'k': '설명회'}
    return {}


def plan(code, name, rows, docs, today, corp=''):
    """한 종목의 일정 줄들"""
    C = clusters(rows, docs); now = quarter(today); out = []; rep = reports(C, corp, now, today) if corp else set()
    qn = lambda q: '%dQ%02d' % (q[1], q[0] % 100)
    add = lambda q, d, st, lb, **k: out.append(dict({'code': code, 'name': name, 'q': qn(q), 'date': d.isoformat(), 'status': st, 'label': lb}, **k))
    for q, g in C.items():
        p = C.get(step(q, -4)) or []; lb_ = labels(p) if len(p) > len(g) else labels(g)      # 아직 한 번만 냈으면 지난해 이름표로
        for x, lb in zip(g, lb_): add(q, x[0], '발표', '보고서' if q in rep else lb, no=x[2])
    # 회사가 알린 날짜: 공시예고 먼저, 같은 종류면 나중에 낸 것(날짜를 고친 정정) 먼저
    noti = []
    for r in rows:
        t = DA.norm(r.get('report_nm'))
        if not ('결산실적공시예고' in t or '기업설명회(IR)개최' in t) or (today - ymd(r['rcept_dt'])).days > 70: continue
        no = r['rcept_no']
        if no not in docs:
            docs[no] = read_notice(no, t); time.sleep(0.15)
        x = docs[no]
        if x and x['d'] >= today.isoformat() and in_season(date.fromisoformat(x['d'])): noti.append((x['k'] != '예고', -int(no), x, no))
    noti.sort(key=lambda z: z[:2])
    for i in range(4):
        q = step(now, i); last = C.get(step(q, -4)) or []; done = len(C.get(q) or [])
        pend = [[biz(x[0] + timedelta(days=364)), lb, None] for x, lb in zip(last, labels(last))][done:]
        if done and pend and (today - C[q][-1][0]).days > 45: pend = []
        mine = [z for z in noti if quarter(date.fromisoformat(z[2]['d'])) == q]
        if not last and not done and mine: pend = [[date.fromisoformat(mine[0][2]['d']), '', None]]
        for _, _, x, no in mine:
            free = [p for p in pend if p[2] is None]
            if not free: break
            d = date.fromisoformat(x['d'])
            if any(p[2] and abs((p[0] - d).days) < 5 for p in pend): continue      # 공시예고 다음 날 설명회처럼 같은 건
            p = min(free, key=lambda p: abs((p[0] - d).days)); p[0], p[2] = d, dict(x, no=no)
        for d, lb, x in pend:
            if x: add(q, d, '확정', lb, no=x['no'], time=x['t'], by=x['k'])
            elif (today - d).days <= 20: add(q, d, '예상', '보고서' if step(q, -4) in rep else lb, base=(d - timedelta(days=364)).isoformat())
    return out


def push():
    DA.git('add', REL)
    r = DA.git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local', 'commit', '-q', '-m', 'auto: 관심 종목 실적 발표일', '--', REL)
    if r.returncode: return
    for _ in range(2):
        DA.pull_rebase(DA.git); r = DA.git('push', '-q', 'origin', 'HEAD:main')
        if not r.returncode: break
    print('  %s 실적 발표일 push' % ('❌' if r.returncode else '✅'))


def run(probe=False):
    now = datetime.now(DA.KST); today = date.fromisoformat(os.environ['SF_TODAY']) if os.environ.get('SF_TODAY') else now.date()
    codes, names = DA.watch_codes(); corp = DA.corp_map(codes); st = DA.read_json(STATE, {}); docs = st.get('docs') or {}
    old = DA.read_json(OUT, {}); items, bad, none = [], [], []
    for c in codes:
        if not corp.get(c): continue
        nm = names.get(c) or c
        try:
            got = plan(c, nm, fetch(corp[c], (today - timedelta(days=BACK)).strftime('%Y%m%d'), today.strftime('%Y%m%d')), docs, today, corp[c])
            items += got
            if not any(x['status'] in ('예상', '확정') for x in got): none.append(nm)
        except Exception as e:
            bad.append(c); print('  ⚠ %s: %s' % (nm, str(e)[:200])); items += [x for x in old.get('items', []) if x['code'] == c]   # 실패한 종목은 옛 값 그대로
        time.sleep(0.12)
    n = len([c for c in codes if corp.get(c)])
    if n and len(bad) == n: raise RuntimeError('전 종목 조회 실패')
    items.sort(key=lambda x: (x['date'], x['code'], x['label']))
    cnt = {k: sum(x['status'] == k for x in items) for k in ('확정', '예상', '발표')}
    print('[%s] 실적 발표일 %d종목 · 확정 %d · 예상 %d · 지난 발표 %d%s%s' % (now.strftime('%m/%d %H:%M'), n, cnt['확정'], cnt['예상'], cnt['발표'], ' · 일정 없음: ' + ', '.join(none) if none else '', ' · 실패 %d' % len(bad) if bad else ''))
    if probe:
        for x in items:
            if x['status'] != '발표' or x['date'] >= (today - timedelta(days=100)).isoformat(): print('  %s %s %s %s%s %s' % (x['date'], x['status'], x['name'], x['q'], ' ' + x['label'] if x['label'] else '', x.get('time') or ''))
        return
    if items != old.get('items') or none != old.get('none'):
        DA.pull_rebase(DA.git)
        DA.write_json(OUT, {'_설명': '(178) 관심 종목 실적 발표일 — VM fetch_earnings_dates.py가 평일 19:10에 씀(바뀔 때만). 확정=회사 공시, 예상=지난해 같은 분기+364일, 발표=실제', 'updated': now.strftime('%Y-%m-%d %H:%M'), 'none': none, 'items': items})
        push()
    keep = {k: v for k, v in docs.items() if k.replace('e:', '')[:8] >= (today - timedelta(days=BACK if k[:2] == 'e:' else 90)).strftime('%Y%m%d')}
    if not bad: DA.write_json(STATE, {'updated': now.strftime('%Y-%m-%d %H:%M'), 'date': today.isoformat(), 'docs': keep})


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--probe', action='store_true'); a = ap.parse_args()
    if not DA.KEY: print('❌ DART_API_KEY 없음 (. ~/.env_secrets)'); sys.exit(1)
    run(a.probe)
