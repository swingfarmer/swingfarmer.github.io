#!/usr/bin/env python3
"""(150) 임시 조회 — DB 일봉 종가가 15:30 공식 종가와 다른 원인 찾기. 화면 출력만, 저장 없음. 끝나면 git rm.

KIS 기간별 시세(FHKST03010100)를 시장 코드 J(KRX)·UN(통합)·NX(NXT)로 나란히 받아
날짜별 종가(stck_clpr)·전일 대비(prdy_vrss)와, output1의 전일 종가(stck_prdy_clpr)·기준가를 보여 줌.
비교용: data/kr/prices/날짜.json 의 15:50 현재가(사이트 종가 기준).

  python3 scripts/close_probe.py            # 003490 005930 000720
  python3 scripts/close_probe.py 012450     # 종목 지정
"""
import os, sys, json, time, urllib.request
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_daily_prices as F

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def call(token, code, mkt, d1, d2):
    url = (f'{F.KIS_BASE}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice'
           f'?FID_COND_MRKT_DIV_CODE={mkt}&FID_INPUT_ISCD={code}&FID_INPUT_DATE_1={d1}&FID_INPUT_DATE_2={d2}'
           f'&FID_PERIOD_DIV_CODE=D&FID_ORG_ADJ_PRC=0')
    req = urllib.request.Request(url, headers={
        'Content-Type': 'application/json; charset=UTF-8', 'authorization': f'Bearer {token}',
        'appkey': F.KIS_APP_KEY, 'appsecret': F.KIS_APP_SECRET, 'tr_id': 'FHKST03010100'})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode('utf-8'))
    except Exception as e:
        return {'rt_cd': 'x', 'msg1': str(e)[:80]}


def snap(d):
    f = os.path.join(ROOT, 'data', 'kr', 'prices', d + '.json')
    try:
        return json.load(open(f, encoding='utf-8'))['prices']
    except Exception:
        return {}


def main():
    codes = sys.argv[1:] or ['003490', '005930', '000720']
    today = date.today()
    d1, d2 = (today - timedelta(days=14)).strftime('%Y%m%d'), today.strftime('%Y%m%d')
    token = F.get_access_token()
    for code in codes:
        print(f'\n===== {code} =====')
        res = {}
        for mkt in ('J', 'UN', 'NX'):
            j = call(token, code, mkt, d1, d2)
            if j.get('rt_cd') != '0':
                print(f'  {mkt}: 오류 {j.get("msg1")}')
                continue
            o1 = j.get('output1') or {}
            print(f'  {mkt} output1: 현재가 {o1.get("stck_prpr")} · 전일종가 {o1.get("stck_prdy_clpr")} · 전일대비 {o1.get("prdy_vrss")} · 기준가칸 {o1.get("stck_sdpr", "-")}')
            for it in (j.get('output2') or [])[:8]:
                res.setdefault(it.get('stck_bsop_date'), {})[mkt] = (it.get('stck_clpr'), it.get('prdy_vrss'), it.get('prdy_vrss_sign'))
            time.sleep(0.2)
        print('  날짜       15:50파일 |  J 종가(전일대비)   | UN 종가(전일대비)  | NX 종가(전일대비) ')
        for dt in sorted(res, reverse=True):
            dd = f'{dt[:4]}-{dt[4:6]}-{dt[6:]}'
            sp = (snap(dd).get(code) or {}).get('price', '-')
            row = res[dt]

            def fm(m):
                v = row.get(m)
                return f'{v[0]:>7}({v[1]:>5})' if v else '      -       '
            print(f'  {dd} {str(sp):>8} | {fm("J")} | {fm("UN")} | {fm("NX")}')


if __name__ == '__main__':
    main()
