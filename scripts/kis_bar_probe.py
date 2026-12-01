#!/usr/bin/env python3
"""(146) 임시 조회 — KIS 일봉을 시장 코드별(J=KRX · NX=NXT · UN=통합)로 나란히 + 우리 DB 값.
화면에만 출력, 저장·DB 쓰기 없음. 확인 끝나면 git rm.

  python3 scripts/kis_bar_probe.py 003490 2026-11-16
"""
import sys, os, json, urllib.request
from datetime import date, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_daily_prices as f

code = sys.argv[1] if len(sys.argv) > 1 else '003490'
start = (sys.argv[2] if len(sys.argv) > 2 else '2026-11-16').replace('-', '')
end = date.today().strftime('%Y%m%d')


def bars(token, mkt):
    url = (f'{f.KIS_BASE}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice'
           f'?FID_COND_MRKT_DIV_CODE={mkt}&FID_INPUT_ISCD={code}&FID_INPUT_DATE_1={start}'
           f'&FID_INPUT_DATE_2={end}&FID_PERIOD_DIV_CODE=D&FID_ORG_ADJ_PRC=0')
    req = urllib.request.Request(url, headers={'Content-Type': 'application/json; charset=UTF-8',
        'authorization': f'Bearer {token}', 'appkey': f.KIS_APP_KEY, 'appsecret': f.KIS_APP_SECRET,
        'tr_id': 'FHKST03010100'})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        return {}, str(e)[:60]
    if d.get('rt_cd') != '0':
        return {}, (d.get('msg1') or 'error')[:60]
    out = {}
    for x in d.get('output2', []):
        if x.get('stck_bsop_date') and x.get('stck_clpr') not in (None, '', '0'):
            out[x['stck_bsop_date']] = '%s/%s/%s/%s v%s' % (x['stck_oprc'], x['stck_hgpr'], x['stck_lwpr'], x['stck_clpr'], x.get('acml_vol'))
    return out, None


def db_bars():
    try:
        import oracledb
        conn = oracledb.connect(user='ADMIN', password=os.environ.get('ORACLE_DB_PASSWORD', ''),
            dsn='db1007_tp', config_dir=f.WALLET_DIR, wallet_location=f.WALLET_DIR,
            wallet_password=os.environ.get('ORACLE_WALLET_PASSWORD', ''))
    except Exception as e:
        return {}, 'DB 연결 안 됨: ' + str(e)[:50]
    cur = conn.cursor()
    cur.execute("SELECT trade_date, open_price, high_price, low_price, close_price, volume FROM daily_prices "
                "WHERE stock_code = :c AND trade_date >= :d ORDER BY trade_date", c=code, d=datetime.strptime(start, '%Y%m%d'))
    out = {r[0].strftime('%Y%m%d'): '%s/%s/%s/%s v%s' % tuple(r[1:]) for r in cur}
    conn.close()
    return out, None


tok = f.get_access_token()
res = {}
for m in ('J', 'NX', 'UN'):
    res[m] = bars(tok, m)
res['DB'] = db_bars()
for k, (_, err) in res.items():
    if err:
        print(f'{k}: ⚠ {err}')
days = sorted(set().union(*[v[0].keys() for v in res.values()]))
print(f'{code} 시가/고가/저가/종가 거래량 — KRX(J) · NXT(NX) · 통합(UN) · 우리 DB')
for dd in days:
    print(dd[4:6] + '/' + dd[6:], ' | '.join('%s %s' % (k, res[k][0].get(dd, '-')) for k in ('J', 'NX', 'UN', 'DB')))
