#!/usr/bin/env python3
"""
(145) 주봉·월봉 긴 기간 → Oracle PERIOD_PRICES — /stock-tools/chart/ 주·월·분기·연봉용
==================================================================================
- 일봉 DB(DAILY_PRICES)는 종목당 약 3년이라 월봉·분기봉·연봉엔 짧다 → KIS 기간별 시세(FHKST03010100)를
  주봉(W)·월봉(M)으로 따로 받아 둔다. 분기봉·연봉은 페이지가 월봉을 묶어서 만듦.
- KRX만(시장 코드 J). 수정주가(FID_ORG_ADJ_PRC=0) — 일봉 DB와 같은 기준.
- 종목: 수집 목록 3개(코스피 1조↑ · 코스피 5천억~1조 · 코스닥 5천억↑).
- 한 번에 100봉까지라 끝 날짜를 앞으로 옮겨 가며 받음. 날짜는 KIS가 주는 그 봉의 기준일 그대로.

사용법 (VM)
  python3 scripts/fetch_period_prices.py --init              # 표 만들기(이미 있으면 그대로)
  python3 scripts/fetch_period_prices.py --full              # 처음 채우기: 주봉 400개·월봉 상장부터 전부 (오래 걸림 → nohup)
  python3 scripts/fetch_period_prices.py                     # 크론: 종목마다 최근 주봉·월봉 1번씩(최근 100봉 덮어쓰기)
  python3 scripts/fetch_period_prices.py --code 003490 --full   # 한 종목만
  python3 scripts/fetch_period_prices.py --only sector --full     # (145) 업종·지수만(scripts/sector_list.csv) — 코드는 IX+업종코드(IX0001 = 코스피, IX1001 = 코스닥)
  python3 scripts/fetch_period_prices.py --only stock             # 종목만
  python3 scripts/fetch_period_prices.py --only etf --full        # (169) ETF만(scripts/etf_list.csv) 처음 채우기
"""
import os, sys, time, argparse
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_daily_prices as base          # 토큰·목록·KIS 호출·지갑 설정 같이 씀
import fetch_sector_prices as fsp          # (145) 업종지수 호출(FHKUP03500100)·업종 목록
import official_close           # (168) 16시 뒤 「오늘」 종가 = 애프터마켓 → 15:30 공식 종가로
import oracledb

WANT_FULL = {'W': 400, 'M': 600}           # 처음 채울 때 최대 봉 수(월봉 600 = 50년 → 상장부터 전부)

DDL = """CREATE TABLE IF NOT EXISTS period_prices (
  period       CHAR(1)      NOT NULL,
  stock_code   VARCHAR2(12) NOT NULL,
  trade_date   DATE         NOT NULL,
  open_price   NUMBER, high_price NUMBER, low_price NUMBER, close_price NUMBER,
  volume       NUMBER, trade_amount NUMBER,
  CONSTRAINT pk_period_prices PRIMARY KEY (period, stock_code, trade_date))"""

MERGE = """MERGE INTO period_prices t
  USING (SELECT :p AS period, :c AS stock_code, :d AS trade_date FROM dual) s
  ON (t.period = s.period AND t.stock_code = s.stock_code AND t.trade_date = s.trade_date)
  WHEN MATCHED THEN UPDATE SET open_price=:op, high_price=:hi, low_price=:lo, close_price=:cl, volume=:vol, trade_amount=:amt
  WHEN NOT MATCHED THEN INSERT (period, stock_code, trade_date, open_price, high_price, low_price, close_price, volume, trade_amount)
    VALUES (:p, :c, :d, :op, :hi, :lo, :cl, :vol, :amt)"""


def connect():
    return oracledb.connect(
        user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''),
        dsn='db1007_tp', config_dir=base.WALLET_DIR, wallet_location=base.WALLET_DIR,
        wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))


def fetch_paged(token, code, period, want):
    """끝 날짜를 앞으로 옮겨 가며 want봉까지(겹치는 날짜는 한 번만)."""
    out, end = [], date.today()
    for _ in range(want // 90 + 3):
        rows, err = base.fetch_daily_chart(token, code, '19800101', end.strftime('%Y%m%d'), period)
        time.sleep(base.CALL_DELAY)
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


def save(conn, period, code, rows):
    if not rows:
        return 0
    cur = conn.cursor()
    if period == 'M':
        # (169) 진행 중인 달의 월봉 날짜 = 그 주 마지막 거래일이라 금요일마다 같은 달 줄이 새로 생겼음
        #       (12월 대한항공: 12/01·12/04·12/11·12/18 네 줄, 12/11은 168 전 애프터마켓 종가) → 가장 최근 봉의 달에서 다른 날짜 줄을 지움
        d = max(r['date'] for r in rows)
        cur.execute("""DELETE FROM period_prices WHERE period = 'M' AND stock_code = :c
                       AND trade_date >= TRUNC(:d, 'MM') AND trade_date < ADD_MONTHS(TRUNC(:d, 'MM'), 1) AND trade_date <> :d""",
                    {'c': code, 'd': d})
    cur.executemany(MERGE,[{'p': period, 'c': code, 'd': r['date'], 'op': r['open'], 'hi': r['high'], 'lo': r['low'],
                             'cl': r['close'], 'vol': r['volume'], 'amt': r.get('amount')} for r in rows])
    conn.commit(); cur.close()
    return len(rows)


def refill(conn, token, code, period):
    """(174) 주가 기준이 바뀐 종목 — 주봉·월봉 전체 다시. 이번 주·이번 달 봉은 빼고(평소 수집 몫) 저장. → (줄 수, 오류)"""
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*), MIN(trade_date) FROM period_prices WHERE period = :p AND stock_code = :c', {'p': period, 'c': code})
    n, first = cur.fetchone(); cur.close()
    rows, err = fetch_paged(token, code, period, max(WANT_FULL[period], (n or 0) + 10))
    if err:
        return 0, err
    if not base.refill_ok(rows, base._d(first)):
        return 0, f'{len(rows or [])}봉만 옴(DB {n}봉) — 저장 안 함'
    t = date.today()
    cut = t - timedelta(days=t.weekday()) if period == 'W' else t.replace(day=1)
    return save(conn, period, code, [r for r in rows if r['date'] < cut]), None


def run_rebase(conn, token):
    """(174) 일봉 수집이 남긴 「기준 바뀐 종목」 목록의 주봉·월봉을 다시 받음."""
    q = base.load_rebase()
    for code, why in list(q['period'].items())[:base.REBASE_MAX]:
        done, bad = [], ''
        for p in ('W', 'M'):
            try:
                n, err = refill(conn, token, code, p)
            except Exception as e:
                n, err = 0, str(e).split(chr(10))[0]
            if err:
                bad = f'{p} {err}'; break
            done.append(f'{p} {n}봉')
        if bad:
            print(f'  ❌ 기준 바뀜 {code}({why}) 주봉·월봉 다시 받기 실패: {bad} — 다음 실행 때 또 함')
            continue
        print(f'  🔁 기준 바뀜 {code}({why}) — {" · ".join(done)} 다시 저장')
        q['period'].pop(code, None)
        base.save_rebase(q)


def etf_close_fix(conn, code, rows, period):
    """(169) ETF는 공식 종가 파일(data/kr/prices)에 없음 → 가장 최근 봉 종가를 일봉 DB(15:42 수집 = 15:30 종가)의 그 주·그 달 마지막 날 값으로."""
    if not rows:
        return 0
    last = max(rows, key=lambda r: r['date'])
    cur = conn.cursor()
    cur.execute("SELECT MAX(trade_date) FROM daily_prices WHERE stock_code = :c", {'c': code})
    row = cur.fetchone()
    dd = row[0].date() if row and row[0] and hasattr(row[0], 'date') else (row[0] if row else None)
    ok = dd and dd >= last['date'] and ((dd - last['date']).days < 7 if period == 'W' else (dd.year, dd.month) == (last['date'].year, last['date'].month))
    if ok:
        cur.execute("SELECT close_price FROM daily_prices WHERE stock_code = :c AND trade_date = :d", {'c': code, 'd': dd})
        r2 = cur.fetchone()
        if r2 and r2[0] and r2[0] != last['close']:
            last['close'] = r2[0]; cur.close(); return 1
    cur.close()
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--init', action='store_true')
    ap.add_argument('--full', action='store_true')
    ap.add_argument('--code', default='')
    ap.add_argument('--only', choices=['stock', 'sector', 'etf'], default='')
    a = ap.parse_args()

    conn = connect()
    if a.init:
        cur = conn.cursor(); cur.execute(DDL); conn.commit(); cur.close()
        print('✅ period_prices 표 준비됨')
        return

    stocks = [] if a.only in ('sector', 'etf') else base.load_stocks(base.KOSPI_LIST) + base.load_stocks(base.KOSPI_MID_LIST) + base.load_stocks(base.KOSDAQ_LIST)
    etfs = [] if a.only in ('sector', 'stock') else base.load_stocks(base.ETF_LIST)   # (169)
    etf_codes = {s['code'] for s in etfs}
    stocks = stocks + etfs
    if a.code:
        stocks = [s for s in stocks if s['code'] == a.code] or [{'code': a.code, 'name': a.code}]
    sectors = [] if (a.only in ('stock', 'etf') or a.code) else fsp.load_sectors()
    token = base.get_access_token()
    print(f'📊 주봉·월봉 수집 {date.today()} {"처음 채우기" if a.full else "최근"} — {len(stocks)}종목 + 업종·지수 {len(sectors)}개', flush=True)
    saved, errs, etf_fixed = 0, [], 0
    for i, s in enumerate(stocks, 1):
        for p in ('W', 'M'):
            if a.full:
                rows, err = fetch_paged(token, s['code'], p, WANT_FULL[p])
            else:
                rows, err = base.fetch_daily_chart(token, s['code'], '19800101', date.today().strftime('%Y%m%d'), p)
                time.sleep(base.CALL_DELAY)
            if err:
                errs.append(f"{s['name']}({p})"); continue
            official_close.fix_latest(rows, s['code'])   # (168) 이번 주·달 봉 종가 → 공식 종가(업종·지수는 애프터마켓 없음)
            if s['code'] in etf_codes:
                etf_fixed += etf_close_fix(conn, s['code'], rows, p)   # (169)
            saved += save(conn, p, s['code'], rows)
        if i % 50 == 0:
            print(f'  [{i}/{len(stocks)}] {saved}건', flush=True)
    if not a.code and not a.only:
        run_rebase(conn, token)      # (174)
    # (145) 업종·지수 — 같은 표에 IX+업종코드로
    for code, nm in sectors:
        for p in ('W', 'M'):
            if a.full:
                rows, err = fsp.fetch_paged(token, code, WANT_FULL[p], p)
            else:
                rows, err = fsp.fetch_sector_daily(token, code, '19800101', date.today().strftime('%Y%m%d'), p)
                time.sleep(fsp.CALL_DELAY)
            if err:
                errs.append(f'{nm}({p})'); continue
            saved += save(conn, p, 'IX' + code, rows)
    if sectors:
        print(f'  업종·지수 {len(sectors)}개 끝', flush=True)
    cur = conn.cursor()
    cur.execute("SELECT period, COUNT(*), COUNT(DISTINCT stock_code), TO_CHAR(MIN(trade_date),'YYYY-MM-DD'), TO_CHAR(MAX(trade_date),'YYYY-MM-DD') FROM period_prices GROUP BY period ORDER BY period")
    for r in cur.fetchall():
        print(f'   {r[0]}: {r[1]}행 · {r[2]}종목 · {r[3]} ~ {r[4]}')
    cur.close(); conn.close()
    print(official_close.summary())
    if etfs:
        print(f'   (169) ETF {len(etfs)}개 — 이번 봉 종가를 일봉 DB 값으로 바꾼 것 {etf_fixed}개')
    print(f'✅ 주봉·월봉 수집 완료: {saved}건 저장/갱신' + (f' · ❌ 실패 {len(errs)}: {", ".join(errs[:10])}' if errs else ''))


if __name__ == '__main__':
    main()
