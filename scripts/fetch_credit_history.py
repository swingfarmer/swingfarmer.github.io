#!/usr/bin/env python3
"""
fetch_credit_history.py — (163) 종목별 신용(융자)·대주 잔고 일별 → ~/sf-private/data/credit/<종목코드>.csv
목적: 🔒 /stock-tools/flow/ 개인 수급 유형 옆에 「신용잔고율·신용 늘었나」를 붙이기(사용자 163 — 개인이 파는데 신용이 늘면?).
소스: KIS FHPST04760000 (/uapi/domestic-stock/v1/quotations/daily-credit-balance) — 한 번에 30행,
      FID_INPUT_DATE_1 = 「결제일자」(매매일 아님 — 보통 매매일 + 2영업일). 가장 옛날 결제일 전날을 넣어 거꾸로 넘김.
      163 credit_probe로 확인: 대한항공·현대건설 2022-11-21~ 990행(종목당 33번 호출 ~11초),
      월요일 16:36 기준 마지막 매매일이 지난주 수요일(12/9) — 2~3영업일 늦게 나옴(결제 뒤 집계).
대상: fetch_flow_history와 같은 목록(fetch_screener 종목, ~479).

쓰는 법(VM):
  python3 scripts/fetch_credit_history.py             # 없는 종목은 STOP까지 거꾸로, 있는 종목은 최근 한 쪽만 덧붙임 → push
  python3 scripts/fetch_credit_history.py --codes 003490,000720   # 몇 종목만
  python3 scripts/fetch_credit_history.py --no-push   # 파일만
처음 한 번은 오래 걸림(~479종목 × 33번, 1시간 반 안팎) → nohup. 중간에 끊겨도 다시 돌리면 이어서 함(앞이 빈 종목은 앞쪽만 더 받음).
칸: 잔고율·공여율 = %, 주 = 주식 수, 금액 = 천원(KIS 원문 그대로 — 163 대한항공 1,395,394주 × 약 2.5만원 ≈ 35억 = 3,542,659천원).
※ 조회 가능 시간은 문서에 없음(16:36에 됨). 「TIME LIMIT」류 메시지가 나오면 바로 멈추고 시각을 찍음.
"""
import os, sys, csv, io, time, datetime, argparse, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import fetch_live_prices as F
from priv_git import pull_rebase
from fetch_screener import load_stock_list

PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
REL_DIR = 'data/credit'
STOP = '20221123'          # 수급 과거 자료(162 --stop) 시작과 맞춤
PATH = '/uapi/domestic-stock/v1/quotations/daily-credit-balance'
TR = 'FHPST04760000'
DELAY = 0.07

COLS = [  # (머리글, KIS 칸)
    ('일자', 'deal_date'), ('결제일', 'stlm_date'), ('종가', 'stck_prpr'),
    ('융자잔고주', 'whol_loan_rmnd_stcn'), ('융자잔고금액', 'whol_loan_rmnd_amt'), ('융자잔고율', 'whol_loan_rmnd_rate'),
    ('융자공여율', 'whol_loan_gvrt'), ('융자신규주', 'whol_loan_new_stcn'), ('융자상환주', 'whol_loan_rdmp_stcn'),
    ('대주잔고주', 'whol_stln_rmnd_stcn'), ('대주잔고율', 'whol_stln_rmnd_rate'),
]
HEAD = [h for h, _ in COLS]


def now():
    return datetime.datetime.now().strftime('%H:%M:%S')


def ymd(d8):
    return datetime.datetime.strptime(d8, '%Y%m%d').date()


class Kis:
    def __init__(self):
        self.tok = None
        self.calls = 0

    def token(self, force=False):
        for _ in range(3):
            self.tok = F.get_token(force_new=force)
            if self.tok:
                return
            print(f'[{now()}] 토큰 대기 75초…', flush=True)
            time.sleep(75)
        print('❌ 토큰 못 받음'); sys.exit(1)

    def page(self, code, d8):
        if not self.tok:
            self.token()
        msg = ''
        for attempt in range(4):
            try:
                d = F.kis_get(PATH, TR, {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_COND_SCR_DIV_CODE': '20476',
                                         'FID_INPUT_ISCD': code, 'FID_INPUT_DATE_1': d8}, self.tok)
            except F.TokenExpired:
                self.token(force=True); continue
            self.calls += 1
            time.sleep(DELAY)
            if str(d.get('rt_cd')) == '0':
                return [r for r in (d.get('output') or []) if r.get('deal_date')]
            msg = f"{d.get('msg_cd')} {d.get('msg1')}"
            if 'OPSQ2001' in msg or 'TIME' in msg.upper():   # 조회 시간 제한 → 바로 멈춤(161 방식)
                print(f'[{now()}] ❌ {msg} — 조회 시간 제한으로 보임. 이 시각을 알려 주고, 다시 돌리면 이어서 함', flush=True)
                sys.exit(2)
            if 'EGW00201' in msg or 'NET' in msg:            # 초당 호출 초과·네트워크 → 쉬었다 다시
                time.sleep(1.5 * (attempt + 1)); continue
            print(f'  ⚠ {code} {d8}: {msg}', flush=True)
            return None
        print(f'  ⚠ {code} {d8}: 4번 다시 해도 실패 ({msg})', flush=True)
        return None


def load(path):
    rows = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for r in csv.DictReader(f):
                rows[r['일자'].replace('-', '')] = r
    return rows


def to_row(k):
    r = {h: (k.get(c) or '').strip() for h, c in COLS}
    for h in ('일자', '결제일'):
        d = r[h]
        if len(d) == 8:
            r[h] = f'{d[:4]}-{d[4:6]}-{d[6:]}'
    return r


def text_of(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=HEAD, lineterminator='\n')
    w.writeheader()
    for k in sorted(rows):
        w.writerow(rows[k])
    return buf.getvalue()


def stlm_of(row):
    return row['결제일'].replace('-', '') if isinstance(row, dict) else row['stlm_date']


def fetch_code(api, code, have):
    """have = 기존 행(키 매매일 YYYYMMDD). 없으면 STOP까지, 있으면 최근 쪽만 덧붙임, 앞이 비었으면(실패로 최근만 받음) 앞쪽도.
    넘기는 날짜는 결제일 기준: 다음 호출 = 이번에 받은 가장 옛날 행의 결제일 전날."""
    guard = (ymd(STOP) + datetime.timedelta(days=8)).strftime('%Y%m%d')
    need_back = (not have) or min(have) > guard
    d8 = (datetime.date.today() + datetime.timedelta(days=4)).strftime('%Y%m%d')   # 결제일은 매매일보다 늦음 → 앞으로 넉넉히
    got = 0
    for _ in range(60):
        rows = api.page(code, d8)
        if rows is None:
            return got, False
        new = 0
        for k in rows:
            key = k['deal_date']
            if key not in have:
                new += 1
            have[key] = to_row(k)
        got += new
        if not rows:
            break
        old = min(rows, key=lambda k: k['deal_date'])
        if old['deal_date'] <= STOP:
            break
        if not need_back and new < len(rows):        # 덧붙이기: 이미 있는 날까지 닿음
            break
        if new == 0:
            lo = min(have)
            if need_back and old['deal_date'] >= lo:  # (162 교훈) 최근 쪽은 이미 있음 → 가진 것 맨 앞 행의 결제일 전날로 건너뜀
                d8 = (ymd(stlm_of(have[lo])) - datetime.timedelta(days=1)).strftime('%Y%m%d')
                continue
            break
        d8 = (ymd(old['stlm_date']) - datetime.timedelta(days=1)).strftime('%Y%m%d')
    return got, True


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def push(n_changed):
    if not n_changed:
        print('바뀐 것 없음 — push 안 함'); return
    git('add', REL_DIR)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local',
            'commit', '-q', '-m', f'auto: 종목별 신용잔고 일별 {datetime.date.today()} ({n_changed}종목)')
    if r.returncode:
        print('❌ commit 실패:', (r.stderr or r.stdout).strip()[-300:]); return
    r = pull_rebase(git)
    if r.returncode:
        print('⚠ pull 실패:', r.stderr.strip()[-300:])
    r = git('push', '-q', 'origin', 'HEAD:main')
    if r.returncode:
        pull_rebase(git); r = git('push', '-q', 'origin', 'HEAD:main')
    print('✅ sf-private push:' if not r.returncode else '❌ push 실패:',
          (git('log', '--oneline', '-1').stdout.strip() if not r.returncode else r.stderr.strip()[-300:]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--codes', default='')
    ap.add_argument('--no-push', action='store_true')
    a = ap.parse_args()
    import fcntl                       # 처음 채우기(nohup)가 19:30 크론과 겹쳐도 두 개가 같이 돌지 않게
    lk = open('/tmp/fetch_credit_history.lock', 'w')
    try:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(f'[{now()}] 이미 다른 실행이 돌고 있음 — 이번 건 건너뜀', flush=True); return
    stocks = load_stock_list()
    if a.codes:
        want = set(a.codes.split(','))
        stocks = [s for s in stocks if s['code'] in want] or [{'code': c, 'name': '', 'market': '', 'sector': ''} for c in want]
    out_dir = os.path.join(PRIV, REL_DIR)
    os.makedirs(out_dir, exist_ok=True)
    api = Kis()
    t0 = time.time()
    changed = fail = streak = 0
    print(f'[{now()}] 시작 — {len(stocks)}종목', flush=True)
    for i, s in enumerate(stocks, 1):
        path = os.path.join(out_dir, f"{s['code']}.csv")
        have = load(path)
        before = text_of(have) if have else ''
        got, ok = fetch_code(api, s['code'], have)
        if not ok:
            fail += 1
            streak += 1
        else:
            streak = 0
        if have:
            t = text_of(have)
            if t != before:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(t)
                changed += 1
        if streak >= 15:      # 연속 실패 = API 쪽 문제 → 헛호출 말고 멈춤, 다시 돌리면 이어서 함
            print(f'[{now()}] ❌ 15종목 연속 실패 — 멈춤. 받은 것까지만 저장', flush=True)
            break
        if i % 20 == 0 or i == len(stocks):
            el = time.time() - t0
            print(f'[{now()}] {i}/{len(stocks)} — 호출 {api.calls}번, 실패 {fail}, {el/60:.1f}분 경과, '
                  f'남은 예상 {el/i*(len(stocks)-i)/60:.1f}분', flush=True)
    print(f'[{now()}] 끝 — 바뀐 종목 {changed}, 실패 {fail}, 호출 {api.calls}번', flush=True)
    if not a.no_push:
        push(changed)


if __name__ == '__main__':
    main()
