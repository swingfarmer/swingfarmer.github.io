#!/usr/bin/env python3
"""
fetch_flow_history.py — (161) 종목별 투자자 매매동향(일별) 2025-01~ 쌓기 → ~/sf-private/data/flow/<종목코드>.csv
목적: 「어느 시점부터 개인이 계속 파는 종목」 찾기(대한항공 방식 — 개인 누적 순매수 고점 뒤 매도 전환).
소스: KIS FHPTJ04160001 (investor-trade-by-stock-daily) — 한 번에 30거래일, 날짜를 앞으로 당기며 여러 번.
      KRX 기준(NXT 빠짐으로 보임). 외국인 = HTS 「외국인 + 기타외국인」. 161 flow_probe로 대한항공 HTS 엑셀과 대조함.
대상: fetch_screener.py 종목 목록(코스피200 + 코스피 중형 + 코스닥, ~479).

쓰는 법(VM):
  python3 scripts/fetch_flow_history.py             # 없는 종목은 2025-01-02까지 거꾸로, 있는 종목은 최근 30일만 덧붙임 → push
  python3 scripts/fetch_flow_history.py --codes 003490,161390   # 몇 종목만
  python3 scripts/fetch_flow_history.py --no-push   # 파일만
  python3 scripts/fetch_flow_history.py --analysis-only   # (164) KIS 안 부름 — 분기 시가(일봉 DB) + 수급 유형 계산 → push
  python3 scripts/fetch_flow_history.py --stop 20230102   # (162) 과거를 더 늘릴 때만(손으로, nohup) — 이미 받은 종목도 앞쪽만 이어 받음
  python3 scripts/fetch_flow_history.py --dir data/flow_long --stop 20080102   # (168) 긴 과거는 따로 폴더에 — data/flow(사이트·분석이 읽음)는 안 건드림.
        처음엔 data/flow 파일을 복사해 시작하고 그 앞쪽만 받음. 분기 시가·수급 유형 계산 안 함. 끊겨도 다시 돌리면 이어서(nohup, 21:45~24:00).
※ 조회 가능 시간 15:40~24:00 (00:00~15:40은 OPSQ2001 TIME LIMIT, 161 확인) — 크론 평일 19:40
처음 한 번은 오래 걸림(~479종목 × 16번 호출, 20~30분) → nohup으로 돌릴 것. 중간에 끊겨도 다시 돌리면 이어서 함.
칸: 수량 = 주, 금액 = 백만원. 파일 하나 = 종목 하나, 날짜 오름차순.
"""
import os, sys, csv, io, time, datetime, argparse, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import fetch_live_prices as F
from priv_git import pull_rebase
from fetch_screener import load_stock_list

PRIV = os.path.expanduser(os.environ.get('SF_PRIV_DIR', '~/sf-private'))
REL_DIR = 'data/flow'
STOP = '20250102'
LONG = False     # (168) --dir 로 긴 과거를 따로 받는 중
PATH = '/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily'
TR = 'FHPTJ04160001'
DELAY = 0.07

COLS = [  # (머리글, KIS 칸)
    ('일자', 'stck_bsop_date'), ('종가', 'stck_clpr'), ('거래량', 'acml_vol'),
    ('개인', 'prsn_ntby_qty'), ('외국인', 'frgn_ntby_qty'), ('기관계', 'orgn_ntby_qty'),
    ('금융투자', 'scrt_ntby_qty'), ('보험', 'insu_ntby_qty'), ('투신', 'ivtr_ntby_qty'),
    ('은행', 'bank_ntby_qty'), ('기타금융', 'mrbn_ntby_qty'), ('연기금등', 'fund_ntby_qty'),
    ('사모펀드', 'pe_fund_ntby_vol'), ('기타법인', 'etc_corp_ntby_vol'),
    ('개인금액', 'prsn_ntby_tr_pbmn'), ('외국인금액', 'frgn_ntby_tr_pbmn'), ('기관금액', 'orgn_ntby_tr_pbmn'),
]
HEAD = [h for h, _ in COLS]


def now():
    return datetime.datetime.now().strftime('%H:%M:%S')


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
        for attempt in range(4):
            try:
                d = F.kis_get(PATH, TR, {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': code,
                                         'FID_INPUT_DATE_1': d8, 'FID_ORG_ADJ_PRC': '', 'FID_ETC_CLS_CODE': ''},
                              self.tok)
            except F.TokenExpired:
                self.token(force=True); continue
            self.calls += 1
            time.sleep(DELAY)
            if str(d.get('rt_cd')) == '0':
                return [r for r in (d.get('output2') or []) if r.get('stck_bsop_date')]
            msg = f"{d.get('msg_cd')} {d.get('msg1')}"
            if 'OPSQ2001' in msg:                       # (161) 이 API는 00:00~15:40 조회 막힘 → 바로 멈춤
                print(f'[{now()}] ❌ {msg} — 이 조회는 15:40~24:00에만 됨. 15:40 뒤 다시 돌리면 이어서 함', flush=True)
                sys.exit(2)
            if 'EGW00201' in msg or 'NET' in msg:      # 초당 호출 초과·네트워크 → 쉬었다 다시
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
    d = r['일자']
    r['일자'] = f'{d[:4]}-{d[4:6]}-{d[6:]}'
    return r


def text_of(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=HEAD, lineterminator='\n')
    w.writeheader()
    for k in sorted(rows):
        w.writerow(rows[k])
    return buf.getvalue()


def official_closes(day=None):
    """(167) 그날 15:30 공식 종가 — fetch_prices 15:50 파일(data/kr/prices/날짜.json, 12/2부터 공식 종가).
    이 API(FHPTJ04160001)의 「오늘」 종가(stck_clpr)는 16시 뒤 받으면 애프터마켓 가격이라(150 규칙, 167 확인:
    12/11 32,100 → 다음 날 31,300으로 바뀜) 오늘 줄 종가만 이 값으로 덮어씀. 지난 날은 다음 실행 때 API가 공식 값으로 다시 줌."""
    day = day or datetime.date.today().isoformat()
    path = os.path.join(SCRIPT_DIR, '..', 'data', 'kr', 'prices', f'{day}.json')
    try:
        import json
        with open(path, encoding='utf-8') as f:
            J = json.load(f)
        if J.get('updated') != day:
            return {}
        return {c: int(v['price']) for c, v in (J.get('prices') or {}).items() if v and v.get('price')}
    except Exception:
        return {}


def fix_today_close(have, code, oc, day=None):
    """have의 오늘 줄 종가를 공식 종가로. 바꿨으면 True."""
    key = (day or datetime.date.today().isoformat()).replace('-', '')
    r = have.get(key)
    if r is None or code not in oc:
        return False
    v = str(oc[code])
    if r.get('종가') == v:
        return False
    r['종가'] = v
    return True


MAX_PAGES = 40   # (168) 한 종목 최대 호출 수(30거래일씩) — --dir 긴 과거 받기 땐 400


def fetch_code(api, code, have):
    """have = 기존 행(키 YYYYMMDD). 없으면 STOP까지, 있으면 최근 한 쪽만(+빈 곳 있으면 이어서)."""
    guard = (datetime.datetime.strptime(STOP, '%Y%m%d') + datetime.timedelta(days=8)).strftime('%Y%m%d')
    need_back = (not have) or min(have) > guard          # (162) STOP 뒤 첫 주 안에서 시작하면 「다 받음」 — 그보다 늦으면 앞쪽을 더 받음
    d8 = datetime.date.today().strftime('%Y%m%d')
    got = 0
    for _ in range(MAX_PAGES):
        rows = api.page(code, d8)
        if rows is None:
            return got, False
        new = 0
        for k in rows:
            key = k['stck_bsop_date']
            if key not in have:
                new += 1
            have[key] = to_row(k)
        got += new
        if not rows:
            break
        oldest = min(k['stck_bsop_date'] for k in rows)
        if oldest <= STOP:
            break
        if not need_back and new < len(rows):        # 덧붙이기: 이미 있는 날까지 닿음
            break
        if new == 0:
            lo = min(have)
            if need_back and oldest >= lo:            # (162) 최근 쪽은 이미 있음 → 가진 것 맨 앞 전날로 건너뛰어 앞쪽 빈 곳 채움
                nd = (datetime.datetime.strptime(lo, '%Y%m%d') - datetime.timedelta(days=1)).strftime('%Y%m%d')
                if nd == d8:                          # (168) 그 앞을 물어도 같은 줄만 옴 = API가 더 옛날은 안 줌 → 끝
                    break
                d8 = nd
                continue
            break
        d8 = (datetime.datetime.strptime(oldest, '%Y%m%d') - datetime.timedelta(days=1)).strftime('%Y%m%d')
    return got, True


def git(*a):
    return subprocess.run(['git', '-C', PRIV] + list(a), capture_output=True, text=True)


def push(n_changed):
    if not n_changed:
        print('바뀐 것 없음 — push 안 함'); return
    git('add', REL_DIR)
    r = git('-c', 'user.name=swingfarmer-vm', '-c', 'user.email=vm@swingfarmer.local',
            'commit', '-q', '-m', f'auto: 종목별 투자자 일별{" (긴 과거 " + REL_DIR + ")" if LONG else ""} {datetime.date.today()} ({n_changed}종목)')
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


def qstarts(d):
    """(164) 이번 분기 첫날·직전 분기 첫날 (date)"""
    q0 = datetime.date(d.year, (d.month - 1) // 3 * 3 + 1, 1)
    p0 = datetime.date(q0.year - 1, 10, 1) if q0.month == 1 else datetime.date(q0.year, q0.month - 3, 1)
    return q0, p0


def write_qopen():
    """(164) 일봉 DB(DAILY_PRICES)에서 이번·직전 분기 첫 거래일 시가 → data/flow/_qopen.json {"YYYY-Qn": {코드: [날짜, 시가]}}.
    flow_analysis가 분기 양봉(종가 > 분기 시가)을 HTS와 같게 판정하려고 읽음 — 파일이 없으면 직전 분기 마지막 종가로 근사."""
    import json, oracledb
    q0, p0 = qstarts(datetime.date.today())
    W = os.path.expanduser('~/wallet')
    conn = oracledb.connect(user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''), dsn='db1007_tp',
                            config_dir=W, wallet_location=W, wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))
    out = {}
    try:
        cur = conn.cursor()
        for st in (p0, q0):
            key = '%d-Q%d' % (st.year, (st.month - 1) // 3 + 1)
            cur.execute("""SELECT stock_code, TO_CHAR(trade_date,'YYYY-MM-DD'), open_price FROM daily_prices
                           WHERE trade_date >= :a AND trade_date < :b ORDER BY trade_date""",
                        a=datetime.datetime(st.year, st.month, st.day), b=datetime.datetime(st.year, st.month, st.day) + datetime.timedelta(days=15))
            m = {}
            for c, d, o in cur:
                if c not in m and o:
                    m[c] = [d, int(o)]
            out[key] = m
    finally:
        conn.close()
    p = os.path.join(PRIV, REL_DIR, '_qopen.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print(f'[{now()}] 분기 시가 — ' + ' · '.join(f'{k} {len(v)}종목' for k, v in out.items()), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--codes', default='')
    ap.add_argument('--no-push', action='store_true')
    ap.add_argument('--stop', default='', help='(162) 이 날짜(YYYYMMDD)까지 거꾸로 받기 — 손으로 과거 늘릴 때만. 평소 크론은 기본 20250102')
    ap.add_argument('--dir', default='', help='(168) 다른 폴더(sf-private 기준, 예: data/flow_long)에 쌓기 — data/flow는 안 건드림')
    ap.add_argument('--analysis-only', action='store_true', help='(164) KIS 안 부르고 분기 시가 + 수급 유형 계산만 → push')
    a = ap.parse_args()
    if a.analysis_only:
        try:
            write_qopen()
        except Exception as e:
            print(f'[{now()}] ⚠ 분기 시가 못 받음(근사값으로 계산): {e!r}', flush=True)
        import flow_analysis
        aj, hj = flow_analysis.run(PRIV, os.path.join(os.path.dirname(SCRIPT_DIR), 'data/kr/prices'))
        print(f"[{now()}] 수급 유형 계산 — {len(aj['stocks'])}종목 · 4개 합산 칸 {sum(1 for x in aj['stocks'] if x.get('tr'))}종목", flush=True)
        if not a.no_push:
            push(1)
        return
    global STOP, REL_DIR, LONG, MAX_PAGES
    if a.stop:
        STOP = a.stop
    seed_dir = None
    if a.dir and a.dir.strip('/') != REL_DIR:
        seed_dir = os.path.join(PRIV, REL_DIR)
        REL_DIR, LONG, MAX_PAGES = a.dir.strip('/'), True, 400
        if not a.stop:
            print('❌ --dir 은 --stop 과 같이 (예: --stop 20080102)'); sys.exit(1)
    stocks = load_stock_list()
    if a.codes:
        want = set(a.codes.split(','))
        stocks = [s for s in stocks if s['code'] in want] or [{'code': c, 'name': '', 'market': '', 'sector': ''} for c in want]
    out_dir = os.path.join(PRIV, REL_DIR)
    os.makedirs(out_dir, exist_ok=True)
    # 종목 목록(이름·시장·업종) — 분석 때 이름 붙이기용
    if not a.codes and not LONG:
        with open(os.path.join(out_dir, '_list.csv'), 'w', encoding='utf-8') as f:
            f.write('code,name,market,sector\n')
            for s in stocks:
                f.write(f"{s['code']},{s['name'].replace(',', ' ')},{s['market']},{s['sector'].replace(',', ' ')}\n")
    api = Kis()
    t0 = time.time()
    changed = fail = streak = 0
    import krx_day
    oc_day = krx_day.last_open().isoformat()   # (182) 휴장일엔 마지막 거래일 줄을 고침(KIS가 그날 종가를 애프터마켓 값으로 줌)
    oc = official_closes(oc_day)    # (167) 오늘 줄 종가 = 15:30 공식 종가
    fixed = 0
    print(f'[{now()}] 시작 — {len(stocks)}종목 · {oc_day} 공식 종가 {len(oc)}종목 읽음', flush=True)
    for i, s in enumerate(stocks, 1):
        path = os.path.join(out_dir, f"{s['code']}.csv")
        have = load(path)
        if not have and seed_dir:          # (168) 긴 과거: data/flow에 있는 최근 쪽을 복사해 시작 → 앞쪽만 받음
            have = load(os.path.join(seed_dir, f"{s['code']}.csv"))
            before = ''
        else:
            before = text_of(have) if have else ''
        got, ok = fetch_code(api, s['code'], have)
        if fix_today_close(have, s['code'], oc, oc_day):
            fixed += 1
        if not ok:
            fail += 1
            streak += 1
            if streak >= 15:      # (161) 연속 실패 = API 쪽 문제(자정 전후 등) → 헛호출 말고 멈춤, 다시 돌리면 이어서 함
                print(f'[{now()}] ❌ 15종목 연속 실패 — 멈춤. 받은 것까지만 저장', flush=True)
                if have and text_of(have) != before:
                    with open(path, 'w', encoding='utf-8') as f:
                        f.write(text_of(have))
                    changed += 1
                break
        else:
            streak = 0
        if have:
            t = text_of(have)
            if t != before:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(t)
                changed += 1
        if i % 20 == 0 or i == len(stocks):
            el = time.time() - t0
            print(f'[{now()}] {i}/{len(stocks)} — 호출 {api.calls}번, 실패 {fail}, {el/60:.1f}분 경과, '
                  f'남은 예상 {el/i*(len(stocks)-i)/60:.1f}분', flush=True)
    print(f'[{now()}] 끝 — 바뀐 종목 {changed}, 실패 {fail}, 호출 {api.calls}번, {oc_day} 종가 공식값으로 고침 {fixed}', flush=True)
    if changed and not LONG:          # (164) 분기 시가(일봉 DB) 먼저 — 4개 합산의 분기 양봉 판정용
        try:
            write_qopen()
        except Exception as e:
            print(f'[{now()}] ⚠ 분기 시가 못 받음(근사값으로 계산): {e!r}', flush=True)
    if changed and not LONG:          # (162) 개인 수급 유형(🔒 /stock-tools/flow/) 같이 계산 → 같은 push에 들어감
        try:
            import flow_analysis
            aj, hj = flow_analysis.run(PRIV, os.path.join(os.path.dirname(SCRIPT_DIR), 'data/kr/prices'))
            print(f"[{now()}] 수급 유형 계산 — {len(aj['stocks'])}종목, 주간 기록 {len(hj['dates'])}주"
                  f" · 업종·테마 {len((aj.get('grp') or {}).get('groups') or [])}묶음 · 본업 {aj.get('fundq')}", flush=True)
        except Exception as e:
            print(f'[{now()}] ⚠ 수급 유형 계산 실패: {e!r}', flush=True)
    if not a.no_push:
        push(changed)


if __name__ == '__main__':
    main()
