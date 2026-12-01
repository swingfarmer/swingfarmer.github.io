#!/usr/bin/env python3
"""
SECTOR_PRICES 일일 수집 — KIS API 업종지수 일봉(FHKUP03500100)
===============================================================
26개 KOSPI 업종지수 OHLCV를 Oracle에 MERGE (upsert).

cron 예시 (평일 20:15, fetch_daily_prices 이후):
  15 20 * * 1-5 . ~/.env_secrets && cd ~/swingfarmer.github.io && python3 scripts/fetch_sector_prices.py >> ~/cron.log 2>&1

사용법:
  python3 scripts/fetch_sector_prices.py            # 최근 30거래일
  python3 scripts/fetch_sector_prices.py --days 200  # 최근 200거래일 (초기 적재)
  python3 scripts/fetch_sector_prices.py --probe      # (145) 코스닥 업종 코드 찾기(1001~1199) → scripts/sector_list.csv 쓰기(저장 안 함)
  python3 scripts/fetch_sector_prices.py --backfill 750  # (145) 업종마다 최근 750거래일(100개씩 나눠 받기)

(145) 업종 목록: scripts/sector_list.csv(코드,이름,시장)가 있으면 그걸 씀(코스피 26 + 코스닥), 없으면 아래 SECTORS(코스피 26).
  코스닥 업종 코드는 1xxx(1001 = 코스닥 종합). 업종 알림(sector_alert.py)은 자기 INDUSTRY_CODES(코스피)만 보니 그대로.
  /sector/ 페이지도 코스피(0으로 시작)만 보여 줌. 종목 차트(/stock-tools/chart/)는 전부.
"""
import os, sys, json, time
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
WALLET_DIR     = os.path.expanduser('~/wallet')
CALL_DELAY     = 0.1

# 26개 KOSPI 업종지수 (은행 0022 제외 — 데이터 없음)
SECTORS = [
    ('0001', '종합'), ('0002', '대형주'), ('0003', '중형주'), ('0004', '소형주'),
    ('0005', '음식료품'), ('0006', '섬유의복'), ('0007', '종이목재'), ('0008', '화학'),
    ('0009', '의약품'), ('0010', '비금속광물'), ('0011', '철강금속'), ('0012', '기계'),
    ('0013', '전기전자'), ('0014', '의료정밀'), ('0015', '운수장비'), ('0016', '유통업'),
    ('0017', '전기가스업'), ('0018', '건설업'), ('0019', '운수창고업'), ('0020', '통신업'),
    ('0021', '금융업'), ('0024', '증권'), ('0025', '보험'),
    ('0026', '서비스업'), ('0027', '제조업'), ('0028', '코스피200'),
]


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LIST_CSV = os.path.join(SCRIPT_DIR, 'sector_list.csv')


def load_sectors():
    """(145) sector_list.csv(코드,이름,시장) → [(code, name)] / 없으면 SECTORS."""
    if not os.path.exists(LIST_CSV):
        return list(SECTORS)
    out = []
    for line in open(LIST_CSV, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        p = line.split(',')
        if len(p) >= 2 and p[0].strip().isdigit():
            out.append((p[0].strip(), p[1].strip()))
    return out or list(SECTORS)


def get_access_token():
    url = f'{KIS_BASE}/oauth2/tokenP'
    body = json.dumps({
        'grant_type': 'client_credentials',
        'appkey': KIS_APP_KEY,
        'appsecret': KIS_APP_SECRET,
    }).encode()
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())['access_token']


def fetch_sector_daily(token, sector_code, date_from, date_to, period='D', want_name=False):
    """업종지수 일봉 조회 — FHKUP03500100. (145) period='W'·'M'도 됨, want_name이면 (rows, err, 업종명)."""
    headers = {
        'Content-Type': 'application/json; charset=utf-8',
        'authorization': f'Bearer {token}',
        'appkey': KIS_APP_KEY,
        'appsecret': KIS_APP_SECRET,
        'custtype': 'P',
        'tr_id': 'FHKUP03500100',
    }
    params = (
        f'FID_COND_MRKT_DIV_CODE=U'
        f'&FID_INPUT_ISCD={sector_code}'
        f'&FID_INPUT_DATE_1={date_from}'
        f'&FID_INPUT_DATE_2={date_to}'
        f'&FID_PERIOD_DIV_CODE={period}'
    )
    url = f'{KIS_BASE}/uapi/domestic-stock/v1/quotations/inquire-daily-indexchartprice?{params}'
    req = urllib.request.Request(url, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except Exception as e:
        return (None, str(e), '') if want_name else (None, str(e))

    if data.get('rt_cd') != '0':
        return (None, data.get('msg1', 'error'), '') if want_name else (None, data.get('msg1', 'error'))

    o1 = data.get('output1') or {}
    nm = (o1.get('hts_kor_isnm') or '').strip() if isinstance(o1, dict) else ''
    items = data.get('output2', [])
    rows = []
    for item in items:
        dt_str = item.get('stck_bsop_date', '')
        close = item.get('bstp_nmix_prpr', '')
        if not dt_str or not close or close == '0':
            continue
        try:
            rows.append({
                'date':   datetime.strptime(dt_str, '%Y%m%d').date(),
                'open':   float(item.get('bstp_nmix_oprc', 0) or 0),
                'high':   float(item.get('bstp_nmix_hgpr', 0) or 0),
                'low':    float(item.get('bstp_nmix_lwpr', 0) or 0),
                'close':  float(close),
                'volume': int(item.get('acml_vol', 0) or 0),
                'amount': int(item.get('acml_tr_pbmn', 0) or 0),
            })
        except:
            continue
    return (rows, None, nm) if want_name else (rows, None)


def fetch_paged(token, code, want, period='D'):
    """(145) 끝 날짜를 앞으로 옮겨 가며 want봉까지(겹치면 한 번만)."""
    out, end, prev = [], date.today(), None
    for _ in range(want // 40 + 5):      # 업종 차트는 한 번에 몇 개를 주는지(50·100) 몰라서 넉넉히
        rows, err = fetch_sector_daily(token, code, '19800101', end.strftime('%Y%m%d'), period)
        time.sleep(CALL_DELAY)
        if err:
            return (out or None), (None if out else err)
        if not rows:
            break
        out.extend(rows)
        oldest = min(r['date'] for r in rows)
        if len(out) >= want or len(rows) < 10 or oldest == prev:
            break
        prev, end = oldest, oldest - timedelta(days=1)
    seen, uniq = set(), []
    for r in sorted(out, key=lambda r: r['date'], reverse=True):
        if r['date'] not in seen:
            seen.add(r['date']); uniq.append(r)
    return uniq[:want], None


# (145) KIS 1xxx 코드는 코스닥만이 아님 — 12/1 --probe 결과로 범위를 나눔. 여기 없는 코드(ESG·레버리지·TR·고배당 등)는 안 넣음.
PROBE_KEEP = [
    (1001, 1001, '코스닥'),     # 코스닥 종합
    (1002, 1033, '코스닥'),     # 코스닥 규모별·업종
    (1035, 1036, '코스피'),     # KOSPI100·50
    (1042, 1045, '코스닥'),     # 소속부(우량·벤처·중견·기술성장)
    (1046, 1065, 'KRX'),        # KRX 섹터지수(헬스케어·은행·철강·증권·정보기술 …)
    (1150, 1160, '코스피200'),  # 코스피200 섹터(K정보기술·K금융 …)
]


def probe_market(code):
    n = int(code)
    for a, b, mk in PROBE_KEEP:
        if a <= n <= b:
            return mk
    return None


def probe(token):
    """(145) 1001~1199 중 최근 값이 있고 PROBE_KEEP 범위인 것 → sector_list.csv (코스피 26 + 나머지). 저장(DB)은 안 함."""
    today = date.today()
    f, t = (today - timedelta(days=20)).strftime('%Y%m%d'), today.strftime('%Y%m%d')
    found = []
    for n in range(1001, 1200):
        code = str(n)
        rows, err, nm = fetch_sector_daily(token, code, f, t, 'D', True)
        time.sleep(CALL_DELAY)
        if rows:
            mk = probe_market(code)
            if mk:
                found.append((code, nm or code, mk))
            print(f'  {code} {nm} ({len(rows)}일){"" if mk else "  — 안 넣음"}', flush=True)
    with open(LIST_CSV, 'w', encoding='utf-8') as fp:
        fp.write(f'# 업종지수 목록 — fetch_sector_prices.py --probe ({today}) · 코드,이름,구분(코스피·코스닥·KRX·코스피200)\n')
        for c, nm in SECTORS:
            fp.write(f'{c},{nm},코스피\n')
        for c, nm, mk in found:
            fp.write(f'{c},{nm.replace(",", " ")},{mk}\n')
    cnt = {}
    for _, _, mk in found:
        cnt[mk] = cnt.get(mk, 0) + 1
    print(f'✅ 1xxx 지수 {len(found)}개 넣음 → scripts/sector_list.csv (코스피 {len(SECTORS)} + ' + ' · '.join(f'{k} {v}' for k, v in cnt.items()) + ')')


def ensure_table(conn):
    cur = conn.cursor()
    try:
        cur.execute("SELECT 1 FROM sector_prices WHERE ROWNUM=1")
    except:
        conn.rollback()
        cur.execute("""CREATE TABLE sector_prices (
            sector_code  VARCHAR2(10)  NOT NULL,
            sector_name  VARCHAR2(40),
            trade_date   DATE          NOT NULL,
            open_price   NUMBER(12,2),
            high_price   NUMBER(12,2),
            low_price    NUMBER(12,2),
            close_price  NUMBER(12,2),
            volume       NUMBER(16),
            trade_amount NUMBER(20),
            CONSTRAINT pk_sector_prices PRIMARY KEY (sector_code, trade_date)
        )""")
        conn.commit()
        print('✅ SECTOR_PRICES 테이블 생성')
    cur.close()


def save_to_oracle(conn, sector_code, sector_name, rows):
    if not rows:
        return 0
    cur = conn.cursor()
    cnt = 0
    for r in rows:
        try:
            cur.execute("""MERGE INTO sector_prices t
                USING (SELECT :code AS sector_code, :dt AS trade_date FROM dual) s
                ON (t.sector_code = s.sector_code AND t.trade_date = s.trade_date)
                WHEN NOT MATCHED THEN INSERT
                    (sector_code, sector_name, trade_date, open_price, high_price, low_price, close_price, volume, trade_amount)
                    VALUES (:code2, :nm, :dt2, :op, :hi, :lo, :cl, :vol, :amt)
                WHEN MATCHED THEN UPDATE SET
                    sector_name=:nm2, open_price=:op2, high_price=:hi2, low_price=:lo2,
                    close_price=:cl2, volume=:vol2, trade_amount=:amt2""",
                {
                    'code': sector_code, 'dt': r['date'],
                    'code2': sector_code, 'nm': sector_name, 'dt2': r['date'],
                    'op': r['open'], 'hi': r['high'], 'lo': r['low'],
                    'cl': r['close'], 'vol': r['volume'], 'amt': r.get('amount'),
                    'nm2': sector_name,
                    'op2': r['open'], 'hi2': r['high'], 'lo2': r['low'],
                    'cl2': r['close'], 'vol2': r['volume'], 'amt2': r.get('amount'),
                })
            cnt += 1
        except Exception as e:
            print(f'    ⚠ {sector_code}/{r["date"]}: {e}')
    conn.commit()
    cur.close()
    return cnt


def main():
    import argparse
    parser = argparse.ArgumentParser(description='SECTOR_PRICES 업종지수 수집')
    parser.add_argument('--days', type=int, default=30, help='최근 N 거래일 (기본: 30)')
    parser.add_argument('--probe', action='store_true', help='(145) 코스닥 업종 코드 찾기 → sector_list.csv')
    parser.add_argument('--backfill', type=int, default=0, help='(145) 업종마다 최근 N거래일(나눠 받기)')
    args = parser.parse_args()

    if not KIS_APP_KEY or not KIS_APP_SECRET:
        print('❌ KIS_APP_KEY / KIS_APP_SECRET 환경변수 필요')
        sys.exit(1)

    token = get_access_token()
    if args.probe:
        return probe(token)
    print(f'=== 업종지수 수집 시작 ({args.backfill or args.days}일) ===')
    print('✅ 토큰 발급')

    # 날짜 범위
    today = date.today()
    date_from = (today - timedelta(days=int(args.days * 1.6))).strftime('%Y%m%d')
    date_to = today.strftime('%Y%m%d')

    conn = oracledb.connect(
        user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''),
        dsn='db1007_tp', config_dir=WALLET_DIR,
        wallet_location=WALLET_DIR,
        wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))
    print('✅ Oracle 연결')

    ensure_table(conn)

    total = 0
    LIST = load_sectors()
    for i, (code, name) in enumerate(LIST):
        if args.backfill:
            rows, err = fetch_paged(token, code, args.backfill)
        else:
            rows, err = fetch_sector_daily(token, code, date_from, date_to)
        if err:
            print(f'  ❌ {code} {name}: {err}')
            continue
        saved = save_to_oracle(conn, code, name, rows)
        total += saved
        print(f'  [{i+1}/{len(LIST)}] {code} {name}: {len(rows)}건 → {saved}건 저장', flush=True)
        time.sleep(CALL_DELAY)

    conn.close()
    print(f'\n=== 완료: 총 {total}건 저장 ===')


if __name__ == '__main__':
    main()
