#!/usr/bin/env python3
"""(160) 미국 주식 일봉 — 차트(/stock-tools/chart/)에서 보고 싶은 종목만 → Oracle US_DAILY_PRICES
==========================================================================
- 원천: 한국투자증권 Open API 해외주식 기간별시세 HHDFS76240000 (/uapi/overseas-price/v1/quotations/dailyprice)
  한 번에 100봉, BYMD(기준일)를 앞으로 옮기며 더 받음, MODP=1 수정주가. 160 조회: 2014년까지 나옴, 2000년은 0봉.
- 종목 목록: VM ~/sf_live/us_chart.json [{s:티커, n:이름}] — 차트 페이지에서 처음 보는 미국 종목을 열면
  관리자 API(POST /api/us/chart-list)가 덧붙임. 파일이 없으면 기본 SPY·QQQ·DAL.
- 받은 상태: ~/sf_live/us_chart_state.json {티커: {x:거래소, first, last, n, err, at}} — 이 스크립트만 씀(API와 안 겹치게)
- 거래소 코드는 모르니 NAS → NYS → AMS 순으로 물어 봉이 오는 곳을 씀. 티커의 - 는 KIS 형식 / 로 바꿔 물음(BRK-B → BRK/B).
- (160) 미국장 중(뉴욕 09:30~16:15)에 돌면 그날 봉은 장중 값이라 빼고 저장.

사용법 (레포 루트에서, . ~/.env_secrets 먼저)
  python3 scripts/fetch_us_daily.py          # 크론 화~토 07:10: 목록 전부 최근 100봉 → DB (MERGE, 중복 없음)
  python3 scripts/fetch_us_daily.py --new    # 크론 10분마다: 아직 안 받은 종목만 과거 전부(최대 약 12년) → DB. 할 일 없으면 KIS 안 부름
  python3 scripts/fetch_us_daily.py --list   # 목록·받은 상태만 화면에 (KIS·DB 안 부름)
"""
import os, sys, json, time, argparse, fcntl
import urllib.request, urllib.parse
from datetime import datetime, date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

KEY = os.environ.get('KIS_APP_KEY', '')
SECRET = os.environ.get('KIS_APP_SECRET', '')
BASE = os.environ.get('KIS_BASE_URL', 'https://openapi.koreainvestment.com:9443')
WALLET_DIR = os.path.expanduser('~/wallet')
SF_LIVE = os.path.expanduser(os.environ.get('SF_LIVE_DIR', '~/sf_live'))
LIST_FILE = os.path.join(SF_LIVE, 'us_chart.json')
STATE_FILE = os.path.join(SF_LIVE, 'us_chart_state.json')
LOCK_FILE = os.path.join(SF_LIVE, 'us_chart.lock')
DEFAULT = [{'s': 'SPY', 'n': 'SPDR S&P 500 ETF'}, {'s': 'QQQ', 'n': 'Invesco QQQ'}, {'s': 'DAL', 'n': 'Delta Air Lines'}]
EXCDS = ['NAS', 'NYS', 'AMS']
OLDEST = '20140101'          # 과거 받기 끝(이보다 앞은 160 조회에서 안 나옴 — 2000년 0봉)
SLEEP = 0.3                  # 요청 사이(초) — 초당 호출 한도 안


def log(*a):
    print(datetime.now().strftime('%m-%d %H:%M:%S'), *a, flush=True)


def read_json(p, default):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def write_json(p, v):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(v, f, ensure_ascii=False)
    os.replace(tmp, p)


def watch_list():
    v = read_json(LIST_FILE, None)
    if not isinstance(v, list):
        v = list(DEFAULT)
    out, seen = [], set()
    for x in v:
        s = str((x or {}).get('s', '')).strip().upper()
        if s and s not in seen:
            seen.add(s); out.append({'s': s, 'n': (x or {}).get('n', '')})
    return out


def kis_sym(s):
    return s.replace('-', '/')


def daily(tok, excd, sym, bymd=''):
    q = urllib.parse.urlencode({'AUTH': '', 'EXCD': excd, 'SYMB': kis_sym(sym), 'GUBN': '0', 'BYMD': bymd, 'MODP': '1'})
    req = urllib.request.Request(f'{BASE}/uapi/overseas-price/v1/quotations/dailyprice?{q}', headers={
        'content-type': 'application/json; charset=utf-8', 'authorization': f'Bearer {tok}',
        'appkey': KEY, 'appsecret': SECRET, 'tr_id': 'HHDFS76240000', 'custtype': 'P'})
    last = None
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                d = json.loads(r.read().decode('utf-8'))
            if d.get('rt_cd') != '0':
                last = f"{d.get('msg_cd', '')} {d.get('msg1', '').strip()}"
                time.sleep(1.5); continue
            out = []
            for x in d.get('output2') or []:
                try:
                    ymd = x.get('xymd') or ''
                    o, h, l, c = (float(x.get(k) or 0) for k in ('open', 'high', 'low', 'clos'))
                    if len(ymd) == 8 and c > 0:
                        out.append((ymd, o or c, h or c, l or c, c, int(float(x.get('tvol') or 0))))
                except ValueError:
                    pass
            return out, None
        except Exception as e:
            last = str(e)[:120]; time.sleep(1.5)
    return None, last


def us_session_date():
    """뉴욕이 장중(평일 09:30~16:15)이면 그날 날짜(YYYYMMDD) — 그 봉은 장중 값이라 뺌. 아니면 None."""
    try:
        from zoneinfo import ZoneInfo
        ny = datetime.now(ZoneInfo('America/New_York'))
    except Exception:
        return None
    if ny.weekday() < 5 and (ny.hour, ny.minute) >= (9, 30) and (ny.hour, ny.minute) <= (16, 15):
        return ny.strftime('%Y%m%d')
    return None


def connect():
    import oracledb
    conn = oracledb.connect(user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''),
                            dsn='db1007_tp', config_dir=WALLET_DIR, wallet_location=WALLET_DIR,
                            wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))
    cur = conn.cursor()
    try:
        cur.execute("""CREATE TABLE us_daily_prices (
            symbol VARCHAR2(12) NOT NULL, trade_date DATE NOT NULL,
            open_price NUMBER(14,4), high_price NUMBER(14,4), low_price NUMBER(14,4), close_price NUMBER(14,4),
            volume NUMBER(16), excd VARCHAR2(4),
            CONSTRAINT us_daily_prices_pk PRIMARY KEY (symbol, trade_date))""")
        log('🆕 테이블 US_DAILY_PRICES 만듦')
    except Exception as e:
        if 'ORA-00955' not in str(e):
            raise
    cur.close()
    return conn


def save(conn, sym, excd, rows):
    if not rows:
        return 0
    cur = conn.cursor()
    # (160) 이름 붙인 자리표 — :1 같은 번호 자리표는 두 번 쓰면 따로 세서(DPY-4009 16개 필요) 이름으로
    cur.executemany("""MERGE INTO us_daily_prices t
        USING (SELECT :s s, TO_DATE(:d,'YYYYMMDD') d FROM dual) x ON (t.symbol = x.s AND t.trade_date = x.d)
        WHEN MATCHED THEN UPDATE SET open_price=:o, high_price=:h, low_price=:l, close_price=:c, volume=:v, excd=:x
        WHEN NOT MATCHED THEN INSERT (symbol, trade_date, open_price, high_price, low_price, close_price, volume, excd)
             VALUES (:s, TO_DATE(:d,'YYYYMMDD'), :o, :h, :l, :c, :v, :x)""",
        [{'s': sym, 'd': r[0], 'o': r[1], 'h': r[2], 'l': r[3], 'c': r[4], 'v': r[5], 'x': excd} for r in rows])
    conn.commit(); cur.close()
    return len(rows)


def find_excd(tok, sym):
    for ex in EXCDS:
        rows, err = daily(tok, ex, sym)
        time.sleep(SLEEP)
        if rows:
            return ex, rows, None
    return None, None, err or '세 거래소(NAS·NYS·AMS) 모두 봉 없음 — 티커 확인'


def backfill(tok, conn, sym, st, skip):
    ex, rows, err = (st.get('x'), None, None) if st.get('x') else find_excd(tok, sym)
    if not ex:
        return {'err': err, 'at': datetime.now().strftime('%Y-%m-%d %H:%M')}
    total, bymd, seen = 0, '', set()
    for _ in range(40):                                   # 100봉 × 40 = 약 16년, OLDEST에서 멈춤
        if rows is None:
            rows, err = daily(tok, ex, sym, bymd)
            time.sleep(SLEEP)
            if rows is None:
                break
        rows = [r for r in rows if r[0] not in seen and r[0] != skip]
        if not rows:
            break
        seen.update(r[0] for r in rows)
        total += save(conn, sym, ex, rows)
        oldest = min(r[0] for r in rows)
        if oldest <= OLDEST:
            break
        bymd = (datetime.strptime(oldest, '%Y%m%d') - timedelta(days=1)).strftime('%Y%m%d')
        rows = None
    first = min(seen) if seen else None
    last = max(seen) if seen else None
    log(f'  {sym} ({ex}) 과거 받기 {total}봉 {first}~{last}')
    return {'x': ex, 'first': first, 'last': last, 'n': total, 'err': None if total else (err or '봉 없음'),
            'at': datetime.now().strftime('%Y-%m-%d %H:%M')}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--new', action='store_true', help='아직 안 받은 종목만 과거 전부')
    ap.add_argument('--list', action='store_true', help='목록·상태만 출력')
    a = ap.parse_args()
    lst, state = watch_list(), read_json(STATE_FILE, {})
    if a.list:
        for x in lst:
            st = state.get(x['s'], {})
            print(f"{x['s']:8} {st.get('x') or '-':4} {st.get('first') or '-'} ~ {st.get('last') or '-'}  {st.get('n') or 0}봉  {st.get('err') or ''}  {x.get('n', '')}")
        return
    today = datetime.now().strftime('%Y-%m-%d')
    def need(s):                                          # 아직 못 받음 — 실패한 종목은 하루 한 번만 다시
        st = state.get(s, {})
        return not st.get('first') and (not st.get('err') or not str(st.get('at', '')).startswith(today))
    todo = [x['s'] for x in lst if need(x['s'])] if a.new else [x['s'] for x in lst]
    if not todo:
        return                                            # --new: 할 일 없으면 조용히 끝 (KIS 안 부름)
    os.makedirs(SF_LIVE, exist_ok=True)
    lock = open(LOCK_FILE, 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log('다른 실행이 돌고 있어 건너뜀'); return
    if not KEY or not SECRET:
        log('❌ KIS 키 없음 — . ~/.env_secrets 먼저'); sys.exit(1)
    import kis_token
    tok = kis_token.issue_token(BASE, KEY, SECRET)
    conn = connect()
    skip = us_session_date()
    if skip:
        log(f'뉴욕 장중 — {skip} 봉은 빼고 저장')
    log(('새 종목 과거 받기: ' if a.new else '최근 100봉: ') + ', '.join(todo))
    fails = []
    for s in todo:
        st = state.get(s, {})
        try:
            if a.new or not st.get('first'):
                state[s] = backfill(tok, conn, s, st, skip)
            else:
                rows, err = daily(tok, st['x'], s)
                time.sleep(SLEEP)
                rows = [r for r in (rows or []) if r[0] != skip]
                n = save(conn, s, st['x'], rows)
                if rows:
                    st['last'] = max(st.get('last') or '', max(r[0] for r in rows))
                    st['at'] = datetime.now().strftime('%Y-%m-%d %H:%M')
                    st['err'] = None
                else:
                    st['err'] = err or '봉 없음'; fails.append(s)
                state[s] = st
                log(f'  {s} {n}봉 → 마지막 {st.get("last")}')
        except Exception as e:
            log(f'  ❌ {s}: {str(e)[:150]}'); fails.append(s)
            state.setdefault(s, {})['err'] = str(e)[:120]
        write_json(STATE_FILE, state)
    conn.close()
    log('끝' + (f' — 실패 {", ".join(fails)}' if fails else ''))
    if fails and not a.new:
        sys.exit(1)


if __name__ == '__main__':
    main()
