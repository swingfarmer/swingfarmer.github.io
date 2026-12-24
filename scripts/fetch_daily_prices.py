#!/usr/bin/env python3
"""
DAILY_PRICES 일일 수집 — KIS API 일봉(FHKST01010900)
=====================================================
당일 포함 최근 5거래일 종가를 Oracle에 MERGE (upsert).
기존 데이터가 있으면 덮어쓰므로 중복 걱정 없음.

cron (150~): 평일 15:42 — vm/crontab.txt. 16시 뒤엔 오늘 봉이 애프터마켓 가격이라 빼고 저장
  42 15 * * 1-5 cd ~/swingfarmer.github.io && . ~/.env_secrets && python3 scripts/fetch_daily_prices.py >> logs/fetch_daily_prices.log 2>&1

사용법:
  python3 scripts/fetch_daily_prices.py            # 최근 5거래일
  python3 scripts/fetch_daily_prices.py --days 20  # 최근 20거래일
  python3 scripts/fetch_daily_prices.py --etf-only --backfill 1100   # (169) ETF만 과거치(약 4년 반, 상장부터)
  python3 scripts/fetch_daily_prices.py --refill 024850,011810       # (174) 그 종목만 일봉·주봉·월봉 전체 다시(분할·권리락 뒤 옛 줄)

(174) 액면분할·권리락 자동 맞춤: 매일 받는 최근 10일 값이 DB의 같은 날 종가와 다르면 주가 기준이 바뀐 것 →
  그 종목만 일봉 전체를 다시 받음. 주봉·월봉은 금 21:35 fetch_period_prices.py가 이어서(목록 ~/sf_state/price_rebase.json).
  거래정지가 풀린 종목도 다시 받음(감자·분할은 보통 정지 뒤 재개 때 기준이 바뀜).
"""
import os, sys, csv, json, time
import urllib.request
from datetime import date, datetime, timedelta

def load_env():
    f = os.path.expanduser('~/.env_secrets')
    if os.path.exists(f):
        for line in open(f):
            line = line.strip()
            if not line or line.startswith('#'): continue
            if line.startswith('export '): line = line[7:]
            if '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
load_env()

import oracledb

KIS_APP_KEY    = os.environ.get('KIS_APP_KEY', '')
KIS_APP_SECRET = os.environ.get('KIS_APP_SECRET', '')
KIS_BASE       = os.environ.get('KIS_BASE_URL', 'https://openapi.koreainvestment.com:9443')

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
KOSPI_LIST  = os.path.join(SCRIPT_DIR, 'kospi200_list.csv')
KOSDAQ_LIST = os.path.join(SCRIPT_DIR, 'kosdaq_list.csv')
KOSPI_MID_LIST = os.path.join(SCRIPT_DIR, 'kospi_mid_list.csv')   # (145) 코스피 5천억~1조, 수집만
ETF_LIST    = os.path.join(SCRIPT_DIR, 'etf_list.csv')         # (169) ETF — 일봉·주봉·월봉·차트만(스크리너·알림 안 섞임)
WALLET_DIR  = os.path.expanduser('~/wallet')
CALL_DELAY  = 0.06


def load_stocks(filepath):
    stocks = []
    if not os.path.exists(filepath):
        return stocks
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split(',')
            if len(parts) >= 2:
                stocks.append({'code': parts[0].strip(), 'name': parts[1].strip()})
    return stocks


def get_access_token():
    """(153) 토큰 발급 — scripts/kis_token.py 공통(실패하면 65초 쉬고 최대 3번)."""
    import kis_token
    return kis_token.issue_token(KIS_BASE, KIS_APP_KEY, KIS_APP_SECRET)


def fetch_daily_chart(token, stock_code, start_date, end_date, period='D'):
    """KIS API FHKST03010100 — 기간별 시세(일봉 기본). (145) period='W'·'M'·'Y'도 됨(fetch_period_prices.py가 씀).
    시장 코드 J = KRX만(NXT·통합 아님)."""
    url = (f'{KIS_BASE}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice'
           f'?FID_COND_MRKT_DIV_CODE=J'
           f'&FID_INPUT_ISCD={stock_code}'
           f'&FID_INPUT_DATE_1={start_date}'
           f'&FID_INPUT_DATE_2={end_date}'
           f'&FID_PERIOD_DIV_CODE={period}'
           f'&FID_ORG_ADJ_PRC=0')

    req = urllib.request.Request(url, headers={
        'Content-Type':  'application/json; charset=UTF-8',
        'authorization': f'Bearer {token}',
        'appkey':        KIS_APP_KEY,
        'appsecret':     KIS_APP_SECRET,
        'tr_id':         'FHKST03010100',
    })

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except Exception as e:
        return None, str(e)

    if data.get('rt_cd') != '0':
        return None, data.get('msg1', 'error')

    items = data.get('output2', [])
    rows = []
    for item in items:
        dt_str = item.get('stck_bsop_date', '')
        close = item.get('stck_clpr', '')
        if not dt_str or not close or close == '0':
            continue
        try:
            rows.append({
                'date':   datetime.strptime(dt_str, '%Y%m%d').date(),
                'open':   int(item.get('stck_oprc', 0) or 0),
                'high':   int(item.get('stck_hgpr', 0) or 0),
                'low':    int(item.get('stck_lwpr', 0) or 0),
                'close':  int(close),
                'volume': int(item.get('acml_vol', 0) or 0),
                'amount': int(item.get('acml_tr_pbmn', 0) or 0),
            })
        except:
            continue
    return rows, None


def fetch_daily_paged(token, stock_code, want):
    """(145) 과거치 채우기 — KIS 일봉은 한 번에 최근 100개까지라 끝 날짜를 앞으로 옮겨 가며 want개까지."""
    out, end = [], date.today()
    for _ in range(want // 90 + 3):
        rows, err = fetch_daily_chart(token, stock_code, '19900101', end.strftime('%Y%m%d'))
        time.sleep(CALL_DELAY)
        if err:
            return (out or None), (None if out else err)
        if not rows:
            break
        out.extend(rows)
        oldest = min(r['date'] for r in rows)
        if len(out) >= want or len(rows) < 50:
            break
        end = oldest - timedelta(days=1)
    seen, uniq = set(), []
    for r in sorted(out, key=lambda r: r['date'], reverse=True):
        if r['date'] not in seen:
            seen.add(r['date']); uniq.append(r)
    return uniq[:want], None


def save_to_oracle(conn, stock_code, rows):
    if not rows:
        return 0
    cur = conn.cursor()
    cnt = 0
    for r in rows:
        try:
            cur.execute("""MERGE INTO daily_prices t
                USING (SELECT :code AS stock_code, :dt AS trade_date FROM dual) s
                ON (t.stock_code = s.stock_code AND t.trade_date = s.trade_date)
                WHEN NOT MATCHED THEN INSERT
                    (stock_code, trade_date, open_price, high_price, low_price, close_price, volume, trade_amount)
                    VALUES (:code2, :dt2, :op, :hi, :lo, :cl, :vol, :amt)
                WHEN MATCHED THEN UPDATE SET
                    open_price=:op2, high_price=:hi2, low_price=:lo2, close_price=:cl2, volume=:vol2, trade_amount=:amt2""",
                {
                    'code': stock_code, 'dt': r['date'],
                    'code2': stock_code, 'dt2': r['date'],
                    'op': r['open'], 'hi': r['high'], 'lo': r['low'],
                    'cl': r['close'], 'vol': r['volume'], 'amt': r.get('amount'),
                    'op2': r['open'], 'hi2': r['high'], 'lo2': r['low'],
                    'cl2': r['close'], 'vol2': r['volume'], 'amt2': r.get('amount'),
                })
            cnt += 1
        except Exception as e:
            print(f'    ⚠ {stock_code}/{r["date"]}: {e}')
    conn.commit()
    cur.close()
    return cnt


# ── (174) 주가 기준이 바뀐 종목(분할·권리락·감자) 옛 줄 다시 받기 ──
REBASE_FILE = os.path.join(os.path.expanduser(os.environ.get('SF_STATE_DIR', '~/sf_state')), 'price_rebase.json')
REBASE_MAX = 30          # 한 번에 다시 받는 종목 수(넘으면 다음 날 이어서)


def load_rebase():
    """{'daily': {코드: 이유}, 'period': {코드: 이유}} — 아직 다시 못 받은 종목."""
    try:
        with open(REBASE_FILE, encoding='utf-8') as f:
            q = json.load(f)
    except Exception:
        q = {}
    return {'daily': dict(q.get('daily') or {}), 'period': dict(q.get('period') or {})}


def save_rebase(q):
    os.makedirs(os.path.dirname(REBASE_FILE), exist_ok=True)
    with open(REBASE_FILE + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(q, f, ensure_ascii=False)
    os.replace(REBASE_FILE + '.tmp', REBASE_FILE)


def _d(v):
    return v.date() if isinstance(v, datetime) else v


def recent_db_closes(conn, start):
    """{코드: {날짜: 종가}} — start 뒤 일봉(기준 바뀜 비교용)."""
    out = {}
    cur = conn.cursor()
    cur.execute('SELECT stock_code, trade_date, close_price FROM daily_prices WHERE trade_date >= :a',
                {'a': datetime.combine(start, datetime.min.time())})
    for c, d, v in cur:
        if v:
            out.setdefault(c, {})[_d(d)] = float(v)
    cur.close()
    return out


def rebase_reason(rows, old, today):
    """새로 받은 rows와 DB에 있던 종가 old({날짜: 종가})를 견줘 기준이 바뀌었으면 이유, 아니면 ''. 오늘 줄은 안 봄."""
    rs = sorted(rows or [], key=lambda r: r['date'])
    past = [r for r in rs if r['date'] != today and old.get(r['date'])]
    if past:
        r = past[0]                                   # 겹치는 가장 옛날 — 여기가 다르면 그 앞 줄도 전부 옛 기준
        o = old[r['date']]
        if abs(r['close'] / o - 1) > 0.003 and abs(r['close'] - o) >= 2:
            return f"{r['date']} {o:g}→{r['close']} ×{r['close'] / o:.4f}"
    for a, b in zip(rs, rs[1:]):
        if not a['volume'] and b['volume']:
            return f"{b['date']} 거래 재개"
    return ''


def refill_ok(rows, first):
    """다시 받은 것이 DB 첫 줄(first)까지 닿았나 — 못 닿으면 앞쪽만 옛 기준으로 남으니 저장하지 않음."""
    return bool(rows) and (first is None or min(r['date'] for r in rows) <= first)


def refill_daily(conn, token, code, skip_today=False):
    """일봉 전체 다시 받기 → (저장한 줄 수, 오류)."""
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*), MIN(trade_date) FROM daily_prices WHERE stock_code = :c', {'c': code})
    n, first = cur.fetchone(); cur.close()
    rows, err = fetch_daily_paged(token, code, (n or 750) + 10)
    if err:
        return 0, err
    if not refill_ok(rows, _d(first)):
        return 0, f'{len(rows or [])}줄만 옴(DB {n}줄) — 저장 안 함'
    if skip_today:
        rows = [r for r in rows if r['date'] != date.today()]
    return save_to_oracle(conn, code, rows), None


def run_rebase(conn, token, q, names, skip_today=False):
    """대기 중인 종목 일봉을 다시 받고 주봉·월봉 대기로 넘김."""
    todo = list(q['daily'].items())
    for code, why in todo[:REBASE_MAX]:
        try:
            n, err = refill_daily(conn, token, code, skip_today)
        except Exception as e:
            n, err = 0, str(e).split(chr(10))[0]
        if err:
            print(f'  ❌ 기준 바뀜 {names.get(code, code)}({why}) 일봉 다시 받기 실패: {err} — 다음 실행 때 또 함')
            continue
        print(f'  🔁 기준 바뀜 {names.get(code, code)}({why}) — 일봉 {n}줄 다시 저장')
        q['daily'].pop(code, None)
        q['period'][code] = why
        save_rebase(q)
    if len(todo) > REBASE_MAX:
        print(f'  ⚠ 기준 바뀜 {len(todo)}종목 — {REBASE_MAX}개만 하고 나머지는 다음 실행')


def save_to_oracle_basic(conn, stock_code, rows):
    """MERGE (거래대금 없는 버전 — 지수용)."""
    if not rows:
        return 0
    cur = conn.cursor()
    cnt = 0
    for r in rows:
        try:
            cur.execute("""MERGE INTO daily_prices t
                USING (SELECT :code AS stock_code, :dt AS trade_date FROM dual) s
                ON (t.stock_code = s.stock_code AND t.trade_date = s.trade_date)
                WHEN NOT MATCHED THEN INSERT
                    (stock_code, trade_date, open_price, high_price, low_price, close_price, volume)
                    VALUES (:code2, :dt2, :op, :hi, :lo, :cl, :vol)
                WHEN MATCHED THEN UPDATE SET
                    open_price=:op2, high_price=:hi2, low_price=:lo2, close_price=:cl2, volume=:vol2""",
                {
                    'code': stock_code, 'dt': r['date'],
                    'code2': stock_code, 'dt2': r['date'],
                    'op': r['open'], 'hi': r['high'], 'lo': r['low'],
                    'cl': r['close'], 'vol': r['volume'],
                    'op2': r['open'], 'hi2': r['high'], 'lo2': r['low'],
                    'cl2': r['close'], 'vol2': r['volume'],
                })
            cnt += 1
        except Exception as e:
            print(f'    ⚠ {stock_code}/{r["date"]}: {e}')
    conn.commit()
    cur.close()
    return cnt


def main():
    import argparse
    parser = argparse.ArgumentParser(description='DAILY_PRICES 일일 수집')
    parser.add_argument('--days', type=int, default=5, help='최근 N 거래일 (기본: 5)')
    parser.add_argument('--backfill', type=int, default=0,
                        help='(145) 종목마다 최근 N거래일까지 과거치 채우기(100개씩 나눠 받음) — 예: --backfill 750 (약 3년)')
    parser.add_argument('--force-today', action='store_true', help='(150) 16시 뒤에도 오늘 봉 저장(애프터마켓 가격일 수 있음)')
    parser.add_argument('--etf-only', action='store_true', help='(169) scripts/etf_list.csv만(지수 KS11·KQ11도 건너뜀)')
    parser.add_argument('--refill', default='', help='(174) 쉼표로 적은 종목만 일봉·주봉·월봉 전체 다시 받고 끝')
    args = parser.parse_args()
    if args.backfill:
        args.days = max(args.days, args.backfill)

    if not KIS_APP_KEY or not KIS_APP_SECRET:
        print('❌ KIS_APP_KEY / KIS_APP_SECRET 환경변수 필요')
        sys.exit(1)

    today = date.today()
    # 달력일 기준 넉넉하게 (주말/공휴일 감안)
    start_dt = today - timedelta(days=args.days * 2)
    start_date = start_dt.strftime('%Y%m%d')
    end_date = today.strftime('%Y%m%d')

    kospi = load_stocks(KOSPI_LIST)
    kosdaq = load_stocks(KOSDAQ_LIST)
    all_stocks = kospi + load_stocks(KOSPI_MID_LIST) + kosdaq + load_stocks(ETF_LIST)   # (169) ETF는 맨 뒤
    if args.etf_only:
        all_stocks = load_stocks(ETF_LIST)

    print(f'📊 DAILY_PRICES 일일 수집: {datetime.now().strftime("%Y-%m-%d %H:%M")}')
    print(f'   기간: {start_date} ~ {end_date} (최근 {args.days}거래일)')
    print(f'   종목: {len(all_stocks)}개')

    # (150) 16:00~20:00(+여유) 사이 KIS J 일봉의 오늘 종가는 KRX 애프터마켓 가격(공식 종가 = 15:30 아님).
    #   그 시간에 돌리면 오늘 봉은 빼고 지난 날만 고침(지난 날은 공식 종가로 나옴 — 150 close_probe로 확인). --force-today로 무시
    now = datetime.now()
    skip_today = (16 <= now.hour or now.hour < 8) and not args.force_today and today.weekday() < 5
    if skip_today:
        print('   ⚠ 16시 뒤 실행 — 오늘 봉은 애프터마켓 가격이라 빼고 저장(다음 15:42 실행이 채움)')
    token = get_access_token()
    print(f'🔑 토큰 발급 완료')

    conn = oracledb.connect(
        user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''),
        dsn='db1007_tp', config_dir=WALLET_DIR, wallet_location=WALLET_DIR,
        wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))

    names = {s['code']: s['name'] for s in all_stocks}
    rebase = load_rebase()
    if args.refill:
        for c in [x.strip().upper() for x in args.refill.split(',') if x.strip()]:
            rebase['daily'][c] = '손 실행'
        save_rebase(rebase)
        run_rebase(conn, token, rebase, names, skip_today)
        import fetch_period_prices as fpp
        fpp.run_rebase(conn, token)
        conn.close()
        return
    old = {} if args.backfill else recent_db_closes(conn, start_dt)      # (174) 저장하기 전 값
    # (182) 쉬는 날(주말·평일 휴장)엔 KIS가 마지막 거래일 종가를 애프터마켓 값으로 줌 → 그날 15:42에 저장한 줄을 덮어쓰지 않음.
    #   DB에 그 줄이 없을 때만 넣고(주식은 공식 종가로), 기준이 바뀐 종목(174)은 그대로 다시 받음
    import krx_day, official_close
    last = None if krx_day.is_open() or args.force_today else krx_day.last_open()
    kept = recent_db_closes(conn, last) if last else {}
    n_kept = 0
    if last:
        print(f'   💤 쉬는 날 — {last} 줄은 이미 저장된 15:42 값을 그대로 둠')

    total_saved = 0
    errors = []

    for i, s in enumerate(all_stocks, 1):
        code = s['code']
        if args.backfill:
            rows, err = fetch_daily_paged(token, code, args.backfill)
        else:
            rows, err = fetch_daily_chart(token, code, start_date, end_date)
        if err:
            errors.append(s['name'])
            time.sleep(CALL_DELAY)
            continue
        if rows and skip_today:
            rows = [r for r in rows if r['date'] != today]   # (150) 애프터마켓 시간엔 오늘 봉 안 넣음
        if rows:
            why = '' if args.backfill else rebase_reason(rows, old.get(code, {}), today)
            if why:
                rebase['daily'][code] = why
                save_rebase(rebase)            # 덮어쓰면 다음 날엔 차이가 안 보이니 저장 전에 적어 둠
            if last and not why:               # (182)
                if kept.get(code, {}).get(last):
                    n_kept += len(rows); rows = [r for r in rows if r['date'] != last]; n_kept -= len(rows)
                else:
                    official_close.fix_daily(rows, code)
            saved = save_to_oracle(conn, code, rows)
            total_saved += saved
        time.sleep(CALL_DELAY)

        # 진행률 (50개마다)
        if i % 50 == 0:
            print(f'  [{i}/{len(all_stocks)}] {total_saved}건 저장...', flush=True)

    if last:
        print(f'   (182) {last} 줄 그대로 둔 종목 {n_kept}/{len(all_stocks)}')
    if rebase['daily']:
        run_rebase(conn, token, rebase, names, skip_today)      # (174)

    # ── KOSPI·KOSDAQ 지수 (네이버 금융 → yfinance 폴백) ──
    import xml.etree.ElementTree as ET

    for nv_sym, yf_sym, db_code, label in ([] if args.etf_only else [
        ('KOSPI', '^KS11', 'KS11', 'KOSPI'),
        ('KOSDAQ', '^KQ11', 'KQ11', 'KOSDAQ'),
    ]):
        idx_rows = []

        # 1차: 네이버 금융 차트 API (인증 불필요, 당일 데이터 즉시)
        try:
            nv_url = f'https://fchart.stock.naver.com/sise.nhn?symbol={nv_sym}&timeframe=day&count={args.days + 5}&requestType=0'
            nv_req = urllib.request.Request(nv_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(nv_req, timeout=10) as resp:
                xml_data = resp.read().decode('euc-kr', errors='replace')
            root = ET.fromstring(xml_data)
            for item in root.iter('item'):
                parts = item.get('data', '').split('|')
                if len(parts) < 6:
                    continue
                dt = datetime.strptime(parts[0], '%Y%m%d').date()
                if dt < start_dt:
                    continue
                cl = float(parts[4])
                if cl > 0:
                    idx_rows.append({
                        'date': dt,
                        'open':   round(float(parts[1]), 2),
                        'high':   round(float(parts[2]), 2),
                        'low':    round(float(parts[3]), 2),
                        'close':  round(cl, 2),
                        'volume': int(float(parts[5])),
                    })
            if idx_rows:
                print(f'  [{label}] 네이버 {len(idx_rows)}건')
        except Exception as e:
            print(f'  [{label}] 네이버 실패({e}), yfinance 시도...')

        # 2차: yfinance 폴백
        if not idx_rows:
            try:
                import yfinance as yf
                idx_end = (today + timedelta(days=1)).isoformat()
                df = yf.Ticker(yf_sym).history(start=start_dt.isoformat(), end=idx_end)
                for idx_dt, row in df.iterrows():
                    dt = idx_dt.date() if hasattr(idx_dt, 'date') else idx_dt
                    cl = row.get('Close')
                    if cl and cl > 0:
                        idx_rows.append({
                            'date': dt,
                            'open':   round(float(row.get('Open', 0)), 2),
                            'high':   round(float(row.get('High', 0)), 2),
                            'low':    round(float(row.get('Low', 0)), 2),
                            'close':  round(float(cl), 2),
                            'volume': int(row.get('Volume', 0)),
                        })
                if idx_rows:
                    print(f'  [{label}] yfinance {len(idx_rows)}건')
            except Exception as e2:
                print(f'  [{label}] ⚠ yfinance도 실패: {e2}')

        # DB 저장
        if idx_rows:
            saved = save_to_oracle_basic(conn, db_code, idx_rows)
            total_saved += saved
            print(f'  [{label}] {saved}건 저장')

    # 결과
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM daily_prices")
    db_total = cur.fetchone()[0]
    cur.execute("""SELECT TO_CHAR(MAX(trade_date),'YYYY-MM-DD') FROM daily_prices""")
    latest = cur.fetchone()[0]
    cur.close()
    conn.close()

    print(f'\n✅ 일일 수집 완료: {total_saved}건 저장/갱신')
    print(f'   DB 총 {db_total}건, 최신일 {latest}')
    if errors:
        print(f'   ❌ 실패: {len(errors)}건')


if __name__ == '__main__':
    main()
