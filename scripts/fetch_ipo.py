#!/usr/bin/env python3
"""
fetch_ipo.py — (177) 공모주 목록 + 상장 첫날 시세 → ~/sf-private/data/raw/ipo/ipo.csv (공모주 과열 지표 검증용)
소스: KIS 예탁원 공모주청약일정(HHKDB669108C0, 한 달씩) + KIS 일봉 J 원주가(FHKST03010100)
  · 상장일 칸이 빈 줄(옛 자료에 많음)은 납입일 뒤 첫 거래일로 채우고 est=1. 청약 전부터 거래되던 종목(코넥스 이전상장·유상증자 등)은 prior=1, 상장일이 비었으면 첫날 시세를 안 넣음
  · 시세가 안 나오는 종목(상장폐지 등)은 줄은 남기고 시세만 빈칸 — 상장 수에는 들어감
  · spac=1 기업인수목적회사(가격이 거의 안 움직여 첫날 수익률 통계에서 뺄 것)
  ※ 첫날 가격 제한: 2023-06-25까지 시가 90~200% + 그날 ±30%(최고 +160%) / 2023-06-26부터 60~400%(최고 +300%) — 앞뒤 수익률을 바로 견주지 말 것
쓰는 법(VM)
  nohup python3 -u scripts/fetch_ipo.py > ~/logs/ipo_full.log 2>&1 &    # 처음(2001~). 끊겨도 다시 돌리면 이어서
  python3 scripts/fetch_ipo.py --recent                                  # 최근 5개월만 다시 받아 덧붙임
칸: 금액 원, r_open·r_close = 공모가 대비 %, r5·r20 = 상장일 포함 5·20번째 거래일 종가의 공모가 대비 %(중간에 액면분할 등이 있으면 틀릴 수 있음)
"""
import os, sys, csv, re, time, datetime, argparse, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_live_prices as F
from priv_git import pull_rebase

PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
REL = 'data/raw/ipo'
DELAY = float(os.environ.get('KIS_DELAY', '0.25'))
COLS = ['subscr', 'pay', 'list', 'code', 'name', 'price', 'spac', 'est', 'prior', 'open', 'high', 'close', 'r_open', 'r_close', 'r5', 'r20', 'lead', 'done']
_tok = [None]; _fail = [0]


def call(path, tr, prm):
    """성공이면 응답, 3번 실패면 None. 이어서 8번 실패면 멈춤"""
    msg = ''
    for k in range(3):
        if not _tok[0]:
            _tok[0] = F.get_token()
            if not _tok[0]: time.sleep(75); continue
        time.sleep(DELAY)
        try: d = F.kis_get(path, tr, prm, _tok[0])
        except F.TokenExpired: _tok[0] = None; continue
        if str(d.get('rt_cd')) == '0': _fail[0] = 0; return d
        msg = '%s %s' % (d.get('msg_cd'), d.get('msg1')); time.sleep(1.5 * (k + 1))
    _fail[0] += 1; print('  ⚠ 실패 %s: %s' % (prm.get('FID_INPUT_ISCD') or prm.get('F_DT'), msg))
    if _fail[0] >= 8: raise SystemExit('❌ 이어서 8번 실패 — 멈춤(받은 것은 저장됨). 다시 돌리면 이어서 함')
    return None


def dt(s):
    m = re.findall(r'\d', s or ''); s = ''.join(m[:8]); return '%s-%s-%s' % (s[:4], s[4:6], s[6:]) if len(s) == 8 and s != '00000000' else ''


def plus(s, n): return (datetime.date.fromisoformat(s) + datetime.timedelta(days=n)).isoformat()


def months(a, b):
    y, m = a.year, a.month
    while (y, m) <= (b.year, b.month):
        n = datetime.date(y + m // 12, m % 12 + 1, 1); yield datetime.date(y, m, 1), n - datetime.timedelta(days=1); y, m = n.year, n.month


def offers(a, b):
    d = call('/uapi/domestic-stock/v1/ksdinfo/pub-offer', 'HHKDB669108C0', {'SHT_CD': '', 'CTS': '', 'F_DT': a.strftime('%Y%m%d'), 'T_DT': b.strftime('%Y%m%d')})
    if d is None: return None
    L = next((v for v in d.values() if isinstance(v, list)), []); out = []
    for x in L:
        code, sub = (x.get('sht_cd') or '').strip(), dt(x.get('subscr_dt')) or dt(x.get('record_date'))
        if not code or not sub: continue
        nm = (x.get('isin_name') or '').strip(); pr = (x.get('fix_subscr_pri') or '').strip()
        out.append({'subscr': sub, 'pay': dt(x.get('pay_dt')), 'list': dt(x.get('list_dt')), 'code': code, 'name': nm, 'price': int(float(pr or 0)),
                    'spac': 1 if '기업인수목적' in nm or '스팩' in nm else 0, 'lead': (x.get('lead_mgr') or '').strip(), 'est': '', 'prior': '', 'done': ''})
    if len(L) >= 100: print('  ⚠ %s 100줄 — 잘렸을 수 있음' % a)
    return out


def bars(code, a, b):
    d = call('/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice', 'FHKST03010100',
             {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': code, 'FID_INPUT_DATE_1': a.replace('-', ''), 'FID_INPUT_DATE_2': b.replace('-', ''), 'FID_PERIOD_DIV_CODE': 'D', 'FID_ORG_ADJ_PRC': '1'})
    if d is None: return None
    o = [(dt(x['stck_bsop_date']), int(x['stck_oprc'] or 0), int(x['stck_hgpr'] or 0), int(x['stck_clpr'] or 0), int(x.get('acml_vol') or 0)) for x in (d.get('output2') or []) if x.get('stck_bsop_date')]
    return sorted(o)


def day1(r, today):
    """첫날 시세 채우기. 아직 상장 전이면 done을 비워 둬 다음에 다시"""
    base = r['list'] or r['pay'] or r['subscr']
    if base > today: return
    B = bars(r['code'], plus(r['subscr'], -20), min(plus(base, 60), today))
    if B is None: return
    before = [x for x in B if x[0] <= r['subscr'] and x[4] > 0]; r['prior'] = 1 if before else 0
    if r['list']: after = [x for x in B if x[0] >= r['list']]; r['est'] = 0
    elif before: after = []
    else:
        after = [x for x in B if x[0] > (r['pay'] or r['subscr'])]; r['est'] = 1
        if after: r['list'] = after[0][0]
    if r['est'] == 0 and after and after[0][0] != r['list']: after = []           # 상장일에 봉이 없으면(날짜 밀림 등) 안 넣음
    p = r['price']
    if after and p > 0 and after[0][1] > 0:
        pc = lambda v: round((v / p - 1) * 100, 1)
        _, r['open'], r['high'], r['close'], _ = after[0]; r['r_open'], r['r_close'] = pc(r['open']), pc(r['close'])
        if len(after) >= 5: r['r5'] = pc(after[4][3])
        if len(after) >= 20: r['r20'] = pc(after[19][3])
    if plus(base, 45) < today: r['done'] = 1             # 20거래일이 지났으면 다시 안 부름


def save(R):
    p = os.path.join(PRIV, REL); os.makedirs(p, exist_ok=True); f = os.path.join(p, 'ipo.csv')
    with open(f + '.tmp', 'w', encoding='utf-8-sig', newline='') as fp:
        w = csv.DictWriter(fp, COLS, extrasaction='ignore', restval=''); w.writeheader()
        for k in sorted(R, key=lambda k: (R[k]['subscr'], k)): w.writerow(R[k])
    os.replace(f + '.tmp', f)


def git(*a): return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def push(n):
    git('add', REL)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local', 'commit', '-q', '-m', 'auto: 공모주 목록·첫날 시세 %d건 %s' % (n, datetime.date.today()))
    if r.returncode: print('바뀐 것 없음 — push 안 함' if 'nothing' in r.stdout else '❌ commit 실패: ' + (r.stderr or r.stdout)[-300:]); return
    for _ in range(2):
        pull_rebase(git); r = git('push', '-q', 'origin', 'HEAD:main')
        if not r.returncode: print('✅ sf-private push: ' + git('log', '--oneline', '-1').stdout.strip()); return
    print('❌ push 실패: ' + r.stderr[-300:])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--recent', action='store_true'); ap.add_argument('--from', dest='frm', default='2001-01-01'); ap.add_argument('--no-push', action='store_true'); A = ap.parse_args()
    T = datetime.date.fromisoformat(os.environ['SF_TODAY']) if os.environ.get('SF_TODAY') else datetime.date.today(); today = T.isoformat()
    f = os.path.join(PRIV, REL, 'ipo.csv'); R = {}
    if os.path.exists(f):
        for r in csv.DictReader(open(f, encoding='utf-8-sig')):
            r['price'] = int(r['price'] or 0); R[r['code'] + r['subscr']] = r
    start = T - datetime.timedelta(days=150) if A.recent else datetime.date.fromisoformat(A.frm); new = 0; miss = []
    for a, b in months(start, T):
        L = offers(a, b)
        if L is None: miss.append(str(a)[:7]); continue
        for x in L:
            k = x['code'] + x['subscr']; o = R.get(k)
            if o is None: R[k] = x; new += 1
            elif not o['done']:                                       # 공모가·상장일이 나중에 채워짐
                for c in ('pay', 'list', 'price', 'lead'):
                    if x[c]: o[c] = x[c]
        if a.month == 1: print('%d년 목록 받는 중 — 지금까지 %d건' % (a.year, len(R)))
    save(R); todo = [r for r in R.values() if not r.get('done')]
    print('목록 %d건 (새로 %d) · 첫날 시세 받을 것 %d건' % (len(R), new, len(todo)) + (' · ⚠ 못 받은 달 ' + ', '.join(miss) if miss else ''))
    try:
        for i, r in enumerate(todo, 1):
            day1(r, today)
            if i % 200 == 0: save(R); print('  진행 %d/%d (%s %s)' % (i, len(todo), r['subscr'], r['name']))
    finally: save(R)
    G = [r for r in R.values() if not int(r['spac'])]; ok = [r for r in G if r.get('r_close') not in ('', None)]
    print('끝: %d건 (스팩 빼고 %d) · 첫날 시세 있음 %d · 상장일 어림 %d · 전부터 거래 %d · 첫 청약 %s' % (len(R), len(G), len(ok), sum(1 for r in G if str(r.get('est')) == '1'), sum(1 for r in G if str(r.get('prior')) == '1'), min((r['subscr'] for r in R.values()), default='-')))
    if not A.no_push: push(len(R))


if __name__ == '__main__':
    main()
