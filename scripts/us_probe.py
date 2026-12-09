#!/usr/bin/env python3
"""(160) 임시 조회 — 한국투자증권 Open API로 미국 주식 일봉이 받아지는지 확인 (화면에만 출력, 저장 안 함).

API: 해외주식 기간별시세 HHDFS76240000 (/uapi/overseas-price/v1/quotations/dailyprice)
     한 번에 100봉, BYMD(기준일)를 앞으로 옮기며 더 받음. MODP=1 수정주가.
보는 것: 응답 칸 이름 · 몇 봉 오는지 · 얼마나 옛날까지 되는지 · 거래소 코드(NAS·NYS·AMS)별로 되는지.
출력에 키·토큰 없음 — 채팅에 붙여도 됨. 확인 끝나면 git rm.

사용법 (레포 루트에서, . ~/.env_secrets 먼저)
  python3 scripts/us_probe.py
"""
import os, sys, json, time, urllib.request, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kis_token

KEY = os.environ.get('KIS_APP_KEY', '')
SECRET = os.environ.get('KIS_APP_SECRET', '')
BASE = os.environ.get('KIS_BASE_URL', 'https://openapi.koreainvestment.com:9443')


def daily(tok, excd, symb, bymd=''):
    q = urllib.parse.urlencode({'AUTH': '', 'EXCD': excd, 'SYMB': symb, 'GUBN': '0', 'BYMD': bymd, 'MODP': '1'})
    req = urllib.request.Request(f'{BASE}/uapi/overseas-price/v1/quotations/dailyprice?{q}', headers={
        'content-type': 'application/json; charset=utf-8', 'authorization': f'Bearer {tok}',
        'appkey': KEY, 'appsecret': SECRET, 'tr_id': 'HHDFS76240000', 'custtype': 'P'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode('utf-8'))


def show(tag, d):
    rows = d.get('output2') or []
    rows = [x for x in rows if x.get('xymd')]
    print(f'── {tag}: rt_cd={d.get("rt_cd")} msg={d.get("msg1", "").strip()} 봉 {len(rows)}개')
    if rows:
        print('   칸:', ','.join(rows[0].keys()))
        print('   output1 칸:', ','.join((d.get('output1') or {}).keys()))
        print('   최근', rows[0].get('xymd'), '시', rows[0].get('open'), '고', rows[0].get('high'), '저', rows[0].get('low'), '종', rows[0].get('clos'), '량', rows[0].get('tvol'))
        print('   가장 옛날', rows[-1].get('xymd'), '종', rows[-1].get('clos'))


def main():
    if not KEY or not SECRET:
        print('❌ KIS 키 없음 — . ~/.env_secrets 먼저'); return
    tok = kis_token.issue_token(BASE, KEY, SECRET)
    for excd, symb in [('NAS', 'AAPL'), ('NYS', 'KO'), ('AMS', 'SPY'), ('NAS', 'QQQ')]:
        try:
            show(f'{excd} {symb}', daily(tok, excd, symb))
        except Exception as e:
            print(f'── {excd} {symb}: 실패 {e}')
        time.sleep(0.5)
    for bymd in ['20230105', '20150105', '20000105']:
        try:
            show(f'NAS AAPL 기준일 {bymd}', daily(tok, 'NAS', 'AAPL', bymd))
        except Exception as e:
            print(f'── 기준일 {bymd}: 실패 {e}')
        time.sleep(0.5)


if __name__ == '__main__':
    main()
